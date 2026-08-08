import json
import calendar
import re
import sqlite3
from datetime import date, datetime, timedelta
from huggingface_hub import InferenceClient
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# =====================================================================
# 0. HUGGING FACE İNTEQRASİYASI
# =====================================================================
HF_API_TOKEN = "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"

client = InferenceClient(
    model="Qwen/Qwen2.5-72B-Instruct", token=HF_API_TOKEN
)


def ask_ai(prompt_text):
    """Hugging Face InferenceClient vasitəsilə sorğu göndərir."""
    try:
        messages = [
            {
                "role": "system",
                "content": "Sən YALNIZ tələb olunan cavabı verən dəqiq maliyyə assistentisən.",
            },
            {"role": "user", "content": prompt_text},
        ]

        response = client.chat_completion(
            messages=messages, max_tokens=300, temperature=0.1
        )

        return response.choices[0].message.content.strip()
    except Exception as e:
        return f"Şəbəkə/API Xətası: {str(e)}"


def safe_parse_json(raw_text):
    """AI cavabından JSON obyektini təhlükəsiz şəkildə çıxarır."""
    json_match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if not json_match:
        return None

    clean_str = json_match.group(0)

    try:
        return json.loads(clean_str)
    except Exception:
        pass

    try:
        fixed_str = clean_str.replace("'", '"')
        return json.loads(fixed_str)
    except Exception:
        pass

    try:
        title_match = re.search(r'"title"\s*:\s*"([^"]+)"', clean_str) or re.search(
            r"'title'\s*:\s*'([^']+)'", clean_str
        )
        amount_match = re.search(r'"amount"\s*:\s*([\d\.]+)', clean_str) or re.search(
            r"'amount'\s*:\s*([\d\.]+)", clean_str
        )
        cat_match = re.search(r'"category"\s*:\s*"([^"]+)"', clean_str) or re.search(
            r"'category'\s*:\s*'([^']+)'", clean_str
        )

        if title_match and amount_match:
            return {
                "title": title_match.group(1),
                "amount": float(amount_match.group(1)),
                "category": (
                    cat_match.group(1) if cat_match else "📦 Digər"
                ),
            }
    except Exception:
        pass

    return None


# =====================================================================
# 1. SƏHİFƏ VƏ DİZAYN AYARLARI
# =====================================================================
st.set_page_config(
    page_title="Personal Expense Detective Pro",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =====================================================================
# 2. VERİLƏNLƏR BAZASI (SQLITE) İDARƏETMƏSİ
# =====================================================================
def init_db():
    conn = sqlite3.connect("expenses_db.db")
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            date TEXT NOT NULL
        )
    """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS category_limits (
            category TEXT PRIMARY KEY,
            limit_amount REAL NOT NULL
        )
    """
    )
    conn.commit()
    conn.close()


def add_expense_db(title, amount, category, expense_date):
    conn = sqlite3.connect("expenses_db.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO expenses (title, amount, category, date) VALUES (?, ?, ?, ?)",
        (title, amount, category, str(expense_date)),
    )
    conn.commit()
    conn.close()


def get_expenses_db():
    conn = sqlite3.connect("expenses_db.db")
    df = pd.read_sql_query("SELECT * FROM expenses", conn)
    conn.close()
    return df


def delete_expense_db(expense_id):
    conn = sqlite3.connect("expenses_db.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    conn.commit()
    conn.close()


def clear_all_expenses_db():
    conn = sqlite3.connect("expenses_db.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM expenses")
    conn.commit()
    conn.close()


def set_category_limit_db(category, limit_amount):
    conn = sqlite3.connect("expenses_db.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO category_limits (category, limit_amount) VALUES (?, ?)",
        (category, limit_amount),
    )
    conn.commit()
    conn.close()


def get_category_limits_db():
    conn = sqlite3.connect("expenses_db.db")
    cursor = conn.cursor()
    cursor.execute("SELECT category, limit_amount FROM category_limits")
    rows = cursor.fetchall()
    conn.close()
    return {row[0]: row[1] for row in rows}


init_db()

# =====================================================================
# 3. SIDEBAR - İDARƏETMƏ PANELSİ
# =====================================================================
st.sidebar.image(
    "https://cdn-icons-png.flaticon.com/512/2845/2845701.png", width=70
)
st.sidebar.title("Maliyyə Paneli")

monthly_budget = st.sidebar.number_input(
    "💳 Aylıq Ümumi Büdcə (AZN):", min_value=50.0, value=1000.0, step=50.0
)

categories_list = [
    "🍔 Yemək & Restoran",
    "🚗 Nəqliyyat",
    "🛒 Market & Alış-veriş",
    "🎉 Əyləncə",
    "💡 Kommunal",
    "📦 Digər",
]

# 🤖 AĞILLI XƏRC ƏLAVƏSİ
st.sidebar.markdown("---")
st.sidebar.subheader("🤖 AI İlə Xərc Əlavə Et")
smart_text = st.sidebar.text_input(
    "Cümlə yazın:", placeholder="məs: restoran 30 azn"
)

if st.sidebar.button("✨ Cümləni Analiz Et & Əlavə Et"):
    if smart_text:
        with st.spinner("Süni intellekt cümləni təhlil edir..."):
            prompt_parse = f"""
İstifadəçi mətni: "{smart_text}"

Aşağıdakı şablona uyğun YALNIZ cüt dırnaq ("") istifadə edərək JSON formatında cavab ver:
{{
  "title": "xərc adı (məs: Restoran)",
  "amount": məbləğ_ədədlə,
  "category": "seçimlərdən biri: 🍔 Yemək & Restoran, 🚗 Nəqliyyat, 🛒 Market & Alış-veriş, 🎉 Əyləncə, 💡 Kommunal, 📦 Digər"
}}
Yalnız xam JSON qaytar.
"""
            raw_response = ask_ai(prompt_parse)
            parsed_data = safe_parse_json(raw_response)

            if parsed_data:
                add_expense_db(
                    parsed_data.get("title", "Xərc"),
                    float(parsed_data.get("amount", 0.0)),
                    parsed_data.get("category", "📦 Digər"),
                    date.today(),
                )
                st.sidebar.success(
                    f"✅ '{parsed_data.get('title')}' ({parsed_data.get('amount')} AZN) əlavə olundu!"
                )
                st.rerun()
            else:
                st.sidebar.error(f"Format oxunmadı. AI Cavabı: {raw_response}")

# MANUALLI XƏRC ƏLAVƏSİ
st.sidebar.markdown("---")
st.sidebar.subheader("➕ Manuallı Xərc Əlavə Et")
with st.sidebar.form("expense_form", clear_on_submit=True):
    item_title = st.text_input(
        "Xərcin Adı:", placeholder="məs: Market, Taksi, Restoran"
    )
    amount = st.number_input("Məbləğ (AZN):", min_value=0.1, step=1.0)
    category = st.selectbox("Kateqoriya:", categories_list)
    expense_date = st.date_input("Tarix:", value=date.today())

    submitted = st.form_submit_button("➕ Əlavə Et", use_container_width=True)
    if submitted and item_title:
        add_expense_db(item_title, amount, category, expense_date)
        st.sidebar.success(f"✅ '{item_title}' əlavə olundu!")
        st.rerun()

# KATEQORİYA LİMİTLƏRİ AYARI
st.sidebar.markdown("---")
st.sidebar.subheader("🎯 Kateqoriya Limitləri")
selected_limit_cat = st.sidebar.selectbox("Kateqoriya Seçin:", categories_list)
limit_val = st.sidebar.number_input(
    "Aylıq Limit (AZN):", min_value=10.0, value=200.0, step=10.0
)
if st.sidebar.button("Limit Təyin Et"):
    set_category_limit_db(selected_limit_cat, limit_val)
    st.sidebar.success(f"✅ {selected_limit_cat} üçün limit {limit_val} AZN edildi!")

st.sidebar.markdown("---")
if st.sidebar.button("🧹 Bütün Bazanı Sıfırla", use_container_width=True):
    clear_all_expenses_db()
    st.rerun()

# =====================================================================
# 4. ƏSAS SƏHİFƏ (DASHBOARD & FILTERS)
# =====================================================================
st.title("🔍 Personal Expense Detective Pro")
st.caption("SQLite Baza Və Hugging Face AI İnteqrasiyalı Maliyyə Sistemi")

df_all = get_expenses_db()

# 📅 TARİX FİLTREDİ
col_f1, col_f2 = st.columns(2)
with col_f1:
    start_date = st.date_input("Başlanğıc Tarixi:", value=date(2026, 1, 1))
with col_f2:
    end_date = st.date_input("Bitiş Tarixi:", value=date.today())

if not df_all.empty:
    df_all["date"] = pd.to_datetime(df_all["date"])
    filtered_df = df_all[
        (df_all["date"] >= pd.to_datetime(start_date))
        & (df_all["date"] <= pd.to_datetime(end_date))
    ]
else:
    filtered_df = df_all

total_spent = filtered_df["amount"].sum() if not filtered_df.empty else 0.0
remaining_budget = monthly_budget - total_spent

# Yuxarı Xülasə Kartları
m1, m2, m3, m4 = st.columns(4)
m1.metric("💳 Aylıq Büdcə", f"{monthly_budget:.2f} AZN")
m2.metric("💸 Seçilən Dövrdə Xərc", f"{total_spent:.2f} AZN")

if remaining_budget < 0:
    m3.metric(
        "⚠️ Qalıq Büdcə",
        f"{remaining_budget:.2f} AZN",
        delta=f"{remaining_budget:.2f} AZN",
        delta_color="inverse",
    )
else:
    m3.metric(
        "✅ Qalıq Büdcə",
        f"{remaining_budget:.2f} AZN",
        delta=f"{remaining_budget:.2f} AZN",
    )

percent_used = (
    (total_spent / monthly_budget) * 100 if monthly_budget > 0 else 0
)
m4.metric("📊 İstifadə Faizi", f"{percent_used:.1f}%")
st.progress(min(percent_used / 100, 1.0))

st.divider()

# =====================================================================
# 5. KATEQORİYA LİMİTLƏRİ VƏ XƏBƏRDARLIQLAR
# =====================================================================
category_limits = get_category_limits_db()
if not filtered_df.empty and category_limits:
    st.subheader("🎯 Kateqoriya Limitləri Statusu")
    cat_spent = filtered_df.groupby("category")["amount"].sum().to_dict()

    col_limits = st.columns(len(category_limits))
    for idx, (cat, lim) in enumerate(category_limits.items()):
        spent = cat_spent.get(cat, 0.0)
        col_target = col_limits[idx % len(col_limits)]
        if spent > lim:
            col_target.error(
                f"⚠️ **{cat}**\n\nXərc: {spent:.1f} / {lim} AZN (Keçilib!)"
            )
        else:
            col_target.success(f"✅ **{cat}**\n\nXərc: {spent:.1f} / {lim} AZN")

st.divider()

# =====================================================================
# 6. QRAFİKLƏR VƏ CƏDVƏL
# =====================================================================
if not filtered_df.empty:
    col_chart1, col_chart2 = st.columns(2)

    with col_chart1:
        st.subheader("📊 Kateqoriyalar Üzrə Bölgü")
        fig_pie = px.pie(
            filtered_df,
            names="category",
            values="amount",
            hole=0.4,
            color_discrete_sequence=px.colors.qualitative.Set3,
        )
        st.plotly_chart(fig_pie, use_container_width=True)

    with col_chart2:
        st.subheader("🔝 Ən Yüksək Xərc Məbləğləri")
        fig_bar = px.bar(
            filtered_df.sort_values(by="amount", ascending=False).head(5),
            x="title",
            y="amount",
            color="category",
            text_auto=True,
        )
        st.plotly_chart(fig_bar, use_container_width=True)

    st.divider()

    # =====================================================================
    # 📈 GƏLƏCƏK XƏRC PROQNOZU (PREDICTION) MODULU
    # =====================================================================
    st.subheader("🔮 Gələcək Xərc Proqnozu (Ayın Sonuna Qədər Təxmin)")

    today = date.today()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    current_day = today.day
    remaining_days = days_in_month - current_day

    # Cari ayın xərclərini hesablayaq
    current_month_df = df_all[
        (df_all["date"].dt.year == today.year)
        & (df_all["date"].dt.month == today.month)
    ]
    current_month_spent = current_month_df["amount"].sum()

    daily_avg = (
        current_month_spent / current_day if current_day > 0 else 0.0
    )
    predicted_additional_spent = daily_avg * remaining_days
    predicted_total_month = current_month_spent + predicted_additional_spent

    p_col1, p_col2, p_col3, p_col4 = st.columns(4)
    p_col1.metric("📅 Keçən Gün Sayı", f"{current_day} / {days_in_month} gün")
    p_col2.metric("📉 Günlük Orta Xərc", f"{daily_avg:.2f} AZN")
    p_col3.metric(
        "🔮 Gözlənilən Ay Sonu Xərc", f"{predicted_total_month:.2f} AZN"
    )

    budget_diff = monthly_budget - predicted_total_month
    if budget_diff >= 0:
        p_col4.metric(
            "✅ Təxmini Qalıq Büdcə",
            f"{budget_diff:.2f} AZN",
            delta=f"+{budget_diff:.2f} AZN",
        )
    else:
        p_col4.metric(
            "⚠️ Təxmini Büdcə Aşımı",
            f"{abs(budget_diff):.2f} AZN",
            delta=f"-{abs(budget_diff):.2f} AZN",
            delta_color="inverse",
        )

    # Proqnoz Qrafiki
    daily_cum = (
        current_month_df.groupby(current_month_df["date"].dt.day)[
            "amount"
        ]
        .sum()
        .reindex(range(1, current_day + 1), fill_value=0)
        .cumsum()
    )

    fig_pred = go.Figure()
    # Real Xərclər Xətti
    fig_pred.add_trace(
        go.Scatter(
            x=list(daily_cum.index),
            y=list(daily_cum.values),
            mode="lines+markers",
            name="Cari Kumulyativ Xərc",
            line=dict(color="#1f77b4", width=3),
        )
    )

    # Proqnoz Xətti (Gələcək günlər üçün)
    pred_days = list(range(current_day, days_in_month + 1))
    pred_values = [
        daily_cum.iloc[-1] + daily_avg * (d - current_day)
        for d in pred_days
    ]

    fig_pred.add_trace(
        go.Scatter(
            x=pred_days,
            y=pred_values,
            mode="lines",
            name="Təxmini Xərc Trendi",
            line=dict(color="#ff7f0e", width=3, dash="dash"),
        )
    )

    # Büdcə Xətti
    fig_pred.add_trace(
        go.Scatter(
            x=[1, days_in_month],
            y=[monthly_budget, monthly_budget],
            mode="lines",
            name="Aylıq Büdcə Limitı",
            line=dict(color="red", width=2, dash="dot"),
        )
    )

    fig_pred.update_layout(
        title="Ay İçi Real Xərc Və Ayın Sonuna Proqnoz Qrafiki",
        xaxis_title="Ayın Günü",
        yaxis_title="Məbləğ (AZN)",
        hovermode="x unified",
    )
    st.plotly_chart(fig_pred, use_container_width=True)

    st.divider()

    st.subheader("📋 Xərclərin Tam Siyahısı")
    c1, c2 = st.columns([3, 1])

    with c1:
        st.dataframe(
            filtered_df[["date", "title", "category", "amount"]].rename(
                columns={
                    "date": "Tarix",
                    "title": "Xərc Adı",
                    "category": "Kateqoriya",
                    "amount": "Məbləğ (AZN)",
                }
            ),
            use_container_width=True,
        )

    with c2:
        st.write("🗑️ **Xərc Sil**")
        delete_options = {
            f"{row['title']} ({row['amount']} AZN) - {row['date'].strftime('%Y-%m-%d')}": row[
                "id"
            ]
            for _, row in filtered_df.iterrows()
        }
        if delete_options:
            selected_to_delete = st.selectbox(
                "Silinəcək xərci seçin:", list(delete_options.keys())
            )
            if st.button("Seçiləni Sil", type="secondary"):
                delete_id = delete_options[selected_to_delete]
                delete_expense_db(delete_id)
                st.success("Xərc silindi!")
                st.rerun()

        st.markdown("---")
        csv_data = filtered_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 CSV İxrac Et",
            data=csv_data,
            file_name="xərclərim.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.divider()

    # =====================================================================
    # 7. AI MALİYYƏ ANALİZİ
    # =====================================================================
    st.subheader("🤖 AI Maliyyə Analizi & Proqnoz Şərhi")

    if st.button(
        "🚀 AI Analizini Başlat", type="primary", use_container_width=True
    ):
        with st.spinner("AI xərclərinizi və proqnozu analiz edir..."):
            category_totals = (
                filtered_df.groupby("category")["amount"].sum().to_dict()
            )

            prompt_analysis = f"""
Sən peşəkar maliyyə məsləhətçisisən.
Aylıq Büdcə: {monthly_budget} AZN
İndiyə qədər olan Xərc: {current_month_spent} AZN ({current_day} gün ərzində)
Günlük Orta Xərc: {daily_avg:.2f} AZN
Gözlənilən Ay Sonu Xərc Proqnozu: {predicted_total_month:.2f} AZN
Kateqoriyalar üzrə xərclər: {json.dumps(category_totals, ensure_ascii=False)}

İstifadəçiyə Azərbaycan dilində qısa, aydın maliyyə təhlili təqdim et. Ayın sonuna qədər büdcədən kənara çıxmamaq üçün 2 praktiki məsləhət ver.
"""
            res_text = ask_ai(prompt_analysis)
            st.info(res_text)
else:
    st.info("💡 Məlumatları görmək üçün sol paneldən xərc daxil edin.")