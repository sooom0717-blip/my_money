import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

# MY MONEY - 개인용 AI 가계부 초기 버전
# 실행: streamlit run app.py
# 참고: 현재 버전은 SQLite 파일(app.db)에 저장합니다.
# Streamlit Community Cloud 배포 시에는 영구 저장을 위해 Supabase 연결이 필요합니다.

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / "app.db"

st.set_page_config(
    page_title="MY MONEY | 나만의 가계부",
    page_icon="💚",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600;700;800&display=swap');
    html, body, [class*="css"] { font-family: 'Noto Sans KR', sans-serif; }
    .stApp { background: #f7f5eb; }
    [data-testid="stHeader"] { background: rgba(247,245,235,0.9); }
    .hero {
        background: linear-gradient(135deg, #174b37, #0d3829);
        color: white; padding: 1.35rem; border-radius: 22px;
        margin: .25rem 0 1rem 0;
    }
    .hero-kicker { font-size: .72rem; letter-spacing: .18em; opacity: .8; font-weight: 700; }
    .hero-total { font-size: 2rem; font-weight: 800; margin: .25rem 0 .7rem 0; }
    .metric-card {
        background: #fffef8; border: 1px solid #e8e4d5; border-radius: 17px;
        padding: 1rem; min-height: 112px;
    }
    .metric-label { color: #66746a; font-size: .82rem; }
    .metric-value { color: #183e30; font-size: 1.35rem; font-weight: 800; margin-top: .3rem; }
    .muted { color: #758078; font-size: .82rem; }
    .stButton > button[kind="primary"] {
        background: #174b37; border-color: #174b37; border-radius: 12px;
    }
    div[data-testid="stTabs"] button { font-weight: 700; }
    </style>
    """,
    unsafe_allow_html=True,
)


def money(value):
    return f"{int(round(value)):,}원"


def connect_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_date TEXT NOT NULL,
            tx_type TEXT NOT NULL,
            budget_type TEXT,
            category TEXT NOT NULL,
            merchant TEXT NOT NULL,
            gross_amount INTEGER NOT NULL,
            discount_rate REAL NOT NULL DEFAULT 0,
            discount_amount INTEGER NOT NULL DEFAULT 0,
            net_amount INTEGER NOT NULL,
            payment_method TEXT NOT NULL,
            memo TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS budgets (
            month TEXT PRIMARY KEY,
            fixed_budget INTEGER NOT NULL,
            living_budget INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS category_budgets (
            month TEXT NOT NULL,
            budget_type TEXT NOT NULL,
            category TEXT NOT NULL,
            amount INTEGER NOT NULL,
            PRIMARY KEY (month, budget_type, category)
        )
        """
    )
    conn.commit()
    return conn


conn = connect_db()


def get_budget(month):
    row = conn.execute(
        "SELECT fixed_budget, living_budget FROM budgets WHERE month = ?", (month,)
    ).fetchone()
    if row:
        return int(row[0]), int(row[1])
    # 초기 제안 예산. 설정 탭에서 언제든 수정할 수 있습니다.
    return 2_003_155, 596_845


def save_budget(month, fixed, living):
    conn.execute(
        """
        INSERT INTO budgets(month, fixed_budget, living_budget)
        VALUES (?, ?, ?)
        ON CONFLICT(month) DO UPDATE SET
            fixed_budget=excluded.fixed_budget,
            living_budget=excluded.living_budget
        """,
        (month, int(fixed), int(living)),
    )
    conn.commit()


FIXED_CATEGORIES = ["보험", "주택담보대출", "관리비", "통신비", "저축·투자", "정기구독", "기타 고정비"]
LIVING_CATEGORIES = ["식비", "카페·간식", "쇼핑", "교통", "의료", "반려동물", "문화·여가", "여행", "경조사", "기타 생활비"]


def get_category_budgets(month):
    rows = conn.execute(
        "SELECT budget_type, category, amount FROM category_budgets WHERE month = ?",
        (month,),
    ).fetchall()
    return {(row[0], row[1]): int(row[2]) for row in rows}


def save_category_budget(month, budget_type, category, amount):
    conn.execute(
        """
        INSERT INTO category_budgets(month, budget_type, category, amount)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(month, budget_type, category)
        DO UPDATE SET amount=excluded.amount
        """,
        (month, budget_type, category, int(amount)),
    )
    conn.commit()


def delete_category_budget(month, budget_type, category):
    conn.execute(
        "DELETE FROM category_budgets WHERE month=? AND budget_type=? AND category=?",
        (month, budget_type, category),
    )
    conn.commit()


def load_transactions(month=None):
    if month:
        rows = conn.execute(
            """
            SELECT id, tx_date, tx_type, budget_type, category, merchant,
                   gross_amount, discount_rate, discount_amount, net_amount,
                   payment_method, memo
            FROM transactions
            WHERE substr(tx_date, 1, 7) = ?
            ORDER BY tx_date DESC, id DESC
            """,
            (month,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, tx_date, tx_type, budget_type, category, merchant,
                   gross_amount, discount_rate, discount_amount, net_amount,
                   payment_method, memo
            FROM transactions
            ORDER BY tx_date DESC, id DESC
            """
        ).fetchall()
    columns = [
        "id", "날짜", "구분", "예산구분", "카테고리", "사용처",
        "할인 전 금액", "할인율", "할인액", "실제 금액",
        "결제수단", "메모"
    ]
    return pd.DataFrame(rows, columns=columns)


def ai_feedback(row, fixed_left, living_left):
    if row["구분"] == "수입":
        return f"수입 {money(row['실제 금액'])}을 기록했어요. 수입 내역은 지출 예산에서 차감하지 않았어요."
    feedback = []
    if row["할인액"] > 0:
        feedback.append(
            f"{row['결제수단']} 할인으로 {money(row['할인액'])}을 절약했어요. 예산에는 실제 부담액 {money(row['실제 금액'])}만 반영했어요."
        )
    if row["예산구분"] == "고정비":
        feedback.append(f"고정비 예산 잔액은 {money(fixed_left)}이에요.")
        if fixed_left < 0:
            feedback.append("고정비 예산을 초과했어요. 다음 달 고정비 항목과 예산을 점검해 보세요.")
    else:
        feedback.append(f"생활비 예산 잔액은 {money(living_left)}이에요.")
        if living_left < 0:
            feedback.append("생활비 예산을 초과했어요. 남은 기간에는 꼭 필요한 지출부터 우선해 보세요.")
        elif living_left < 100_000:
            feedback.append("생활비 잔액이 10만 원 미만이에요. 남은 기간 지출을 조금 더 신중하게 관리해 봐요.")
    return " ".join(feedback)


today = date.today()
current_month = today.strftime("%Y-%m")

if "selected_month" not in st.session_state:
    st.session_state.selected_month = current_month
if "last_feedback" not in st.session_state:
    st.session_state.last_feedback = ""

st.markdown(
    f"""
    <div class="hero">
      <div class="hero-kicker">MY MONEY</div>
      <div style="font-size:1.35rem;font-weight:800;">나의 재정 대시보드</div>
      <div style="opacity:.8;font-size:.86rem;">{today.strftime('%Y년 %m월 %d일')}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

month = st.text_input("조회 월 (YYYY-MM)", value=st.session_state.selected_month, max_chars=7)
if len(month) == 7 and month[4] == "-":
    st.session_state.selected_month = month
else:
    st.warning("조회 월은 2026-12 형식으로 입력해 주세요.")
    month = st.session_state.selected_month

fixed_budget, living_budget = get_budget(month)
df = load_transactions(month)

expenses = df[df["구분"] == "지출"] if not df.empty else pd.DataFrame()
incomes = df[df["구분"] == "수입"] if not df.empty else pd.DataFrame()

fixed_spent = int(expenses.loc[expenses["예산구분"] == "고정비", "실제 금액"].sum()) if not expenses.empty else 0
living_spent = int(expenses.loc[expenses["예산구분"] == "생활비", "실제 금액"].sum()) if not expenses.empty else 0
total_spent = fixed_spent + living_spent
total_income = int(incomes["실제 금액"].sum()) if not incomes.empty else 0
saved_discount = int(expenses["할인액"].sum()) if not expenses.empty else 0
fixed_left = fixed_budget - fixed_spent
living_left = living_budget - living_spent

st.markdown(
    f"""
    <div class="hero">
      <div style="font-size:.82rem;opacity:.82;">이번 달 총지출</div>
      <div class="hero-total">{money(total_spent)}</div>
      <div style="display:flex;gap:1rem;flex-wrap:wrap;font-size:.82rem;">
        <span>수입 {money(total_income)}</span>
        <span>수입 - 지출 {money(total_income-total_spent)}</span>
        <span>할인 절약 {money(saved_discount)}</span>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

m1, m2 = st.columns(2)
with m1:
    st.markdown(
        f'<div class="metric-card"><div class="metric-label">고정비 잔액</div>'
        f'<div class="metric-value">{money(fixed_left)}</div>'
        f'<div class="muted">사용 {money(fixed_spent)} / 예산 {money(fixed_budget)}</div></div>',
        unsafe_allow_html=True,
    )
    st.progress(min(max(fixed_spent / fixed_budget, 0), 1) if fixed_budget > 0 else 0)
with m2:
    st.markdown(
        f'<div class="metric-card"><div class="metric-label">생활비 잔액</div>'
        f'<div class="metric-value">{money(living_left)}</div>'
        f'<div class="muted">사용 {money(living_spent)} / 예산 {money(living_budget)}</div></div>',
        unsafe_allow_html=True,
    )
    st.progress(min(max(living_spent / living_budget, 0), 1) if living_budget > 0 else 0)

category_budget_map = get_category_budgets(month)
with st.expander("세부 카테고리 예산 현황 보기"):
    if not category_budget_map:
        st.caption("아직 세부 예산을 설정하지 않았어요. 설정 메뉴에서 보험료, 식비 등의 예산을 입력할 수 있어요.")
    else:
        for budget_type, category_list in [("고정비", FIXED_CATEGORIES), ("생활비", LIVING_CATEGORIES)]:
            configured = [(cat, category_budget_map[(budget_type, cat)]) for cat in category_list if (budget_type, cat) in category_budget_map]
            if configured:
                st.markdown(f"**{budget_type}**")
                for cat, cat_budget in configured:
                    cat_spent = int(expenses.loc[(expenses["예산구분"] == budget_type) & (expenses["카테고리"] == cat), "실제 금액"].sum()) if not expenses.empty else 0
                    cat_left = cat_budget - cat_spent
                    st.caption(f"{cat} · 사용 {money(cat_spent)} / 예산 {money(cat_budget)} / 잔액 {money(cat_left)}")
                    st.progress(min(max(cat_spent / cat_budget, 0), 1) if cat_budget > 0 else 0)

st.write("")
tab_home, tab_add, tab_stats, tab_ai, tab_settings = st.tabs(
    ["🏠 홈", "➕ 거래 입력", "📊 통계", "✨ AI 코치", "⚙️ 설정"]
)

with tab_home:
    st.subheader("최근 거래 내역")
    if df.empty:
        st.info("아직 기록된 거래가 없어요. '거래 입력'에서 첫 거래를 추가해 보세요.")
    else:
        show = df.head(8).copy()
        show["금액"] = show.apply(
            lambda r: ("+" if r["구분"] == "수입" else "-") + money(r["실제 금액"]), axis=1
        )
        st.dataframe(
            show[["날짜", "사용처", "카테고리", "예산구분", "결제수단", "금액"]],
            use_container_width=True,
            hide_index=True,
        )
    st.caption("고정비와 생활비 잔액은 실제 부담액 기준으로 계산합니다.")

with tab_add:
    st.subheader("새 거래 기록")
    with st.form("transaction_form", clear_on_submit=True):
        tx_type = st.radio("거래 종류", ["지출", "수입"], horizontal=True)
        tx_date = st.date_input("날짜", value=today)
        gross = st.number_input("금액 (할인 전 금액)", min_value=1, step=1000, value=10000)
        merchant = st.text_input("사용처 / 거래처", placeholder="예: 마트, 보험료, 급여")
        if tx_type == "지출":
            budget_type = st.radio("예산 구분", ["생활비", "고정비"], horizontal=True)
            if budget_type == "고정비":
                categories = FIXED_CATEGORIES
            else:
                categories = LIVING_CATEGORIES
            category = st.selectbox("카테고리", categories)
            payment = st.selectbox(
                "결제 수단",
                ["일반 결제", "온누리상품권", "광주상생카드", "현금", "체크카드", "신용카드", "계좌이체", "기타"],
            )
            rates = {"온누리상품권": 0.07, "광주상생카드": 0.10}
            rate = rates.get(payment, 0.0)
            discount = int(round(gross * rate))
            net = int(gross - discount)
            st.info(
                f"할인율 {rate:.0%} · 할인액 {money(discount)} · 실제 부담액 {money(net)}"
            )
        else:
            budget_type = None
            category = st.selectbox("수입 카테고리", ["급여", "상여금", "용돈", "환급", "기타 수입"])
            payment = st.selectbox("입금 수단", ["계좌이체", "현금", "기타"])
            rate, discount, net = 0.0, 0, int(gross)
            st.caption("수입은 고정비·생활비 예산에서 차감하지 않습니다.")
        memo = st.text_input("메모 (선택)")
        submitted = st.form_submit_button("기록 저장하기", type="primary", use_container_width=True)

    if submitted:
        if not merchant.strip():
            st.error("사용처 또는 거래처를 입력해 주세요.")
        else:
            conn.execute(
                """
                INSERT INTO transactions
                (tx_date, tx_type, budget_type, category, merchant, gross_amount,
                 discount_rate, discount_amount, net_amount, payment_method, memo, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx_date.isoformat(), tx_type, budget_type, category, merchant.strip(),
                    int(gross), float(rate), int(discount), int(net), payment, memo.strip(),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            conn.commit()
            new_fixed = fixed_spent + (net if tx_type == "지출" and budget_type == "고정비" else 0)
            new_living = living_spent + (net if tx_type == "지출" and budget_type == "생활비" else 0)
            latest = {
                "구분": tx_type, "예산구분": budget_type, "실제 금액": net,
                "할인액": discount, "결제수단": payment,
            }
            st.session_state.last_feedback = ai_feedback(
                latest, fixed_budget - new_fixed, living_budget - new_living
            )
            st.success("거래를 저장했어요!")
            st.rerun()

    if st.session_state.last_feedback:
        st.markdown("#### ✨ 방금 입력한 거래 피드백")
        st.success(st.session_state.last_feedback)

with tab_stats:
    st.subheader("소비 통계")
    if expenses.empty:
        st.info("이 달의 지출 내역이 쌓이면 통계를 보여드릴게요.")
    else:
        category_totals = expenses.groupby("카테고리")["실제 금액"].sum().sort_values(ascending=False)
        st.write("카테고리별 지출")
        st.bar_chart(category_totals)
        st.write("고정비와 생활비 비교")
        st.bar_chart(pd.Series({"고정비": fixed_spent, "생활비": living_spent}))
        st.metric("이번 달 할인 절약액", money(saved_discount))
        st.metric("할인 전 구매 금액", money(int(expenses["할인 전 금액"].sum())))

with tab_ai:
    st.subheader("✨ AI 재정 코치")
    st.info(
        "현재는 거래 내역과 예산을 바탕으로 기본 규칙형 피드백을 제공합니다. "
        "실제 생성형 AI 상담은 보안 설정 후 API를 연결하는 다음 단계에서 활성화할 예정입니다."
    )
    st.write(f"이번 달 지출은 {money(total_spent)}, 수입은 {money(total_income)}이에요.")
    if fixed_left < 0:
        st.warning(f"고정비 예산을 {money(-fixed_left)} 초과했어요.")
    if living_left < 0:
        st.warning(f"생활비 예산을 {money(-living_left)} 초과했어요.")
    elif living_left < 100_000:
        st.warning("생활비 잔액이 10만 원 미만이에요. 남은 기간 지출을 점검해 보세요.")
    if saved_discount:
        st.success(f"지역화폐 할인 등으로 {money(saved_discount)}을 절약했어요.")
    if not expenses.empty:
        top_category = expenses.groupby("카테고리")["실제 금액"].sum().idxmax()
        top_amount = int(expenses.groupby("카테고리")["실제 금액"].sum().max())
        st.write(f"현재 가장 많이 지출한 카테고리는 **{top_category}**이며 {money(top_amount)}이에요.")

with tab_settings:
    st.subheader("월 예산 설정")
    st.caption(f"{month} 예산을 설정합니다.")
    with st.form("budget_form"):
        new_fixed = st.number_input(
            "월 고정비 예산", min_value=0, step=10000, value=int(fixed_budget)
        )
        new_living = st.number_input(
            "월 생활비 예산", min_value=0, step=10000, value=int(living_budget)
        )
        budget_submit = st.form_submit_button("예산 저장", type="primary", use_container_width=True)
    if budget_submit:
        save_budget(month, new_fixed, new_living)
        st.success("예산을 저장했어요.")
        st.rerun()

    st.divider()
    st.subheader("세부 카테고리 예산 편집")
    st.caption("보험료, 관리비, 식비처럼 항목별 월 예산을 따로 설정할 수 있어요. 이 금액은 고정비·생활비 전체 예산 안에서 세부 관리용으로 사용됩니다.")
    category_budget_type = st.radio("예산 종류", ["고정비", "생활비"], horizontal=True, key="category_budget_type")
    category_options = FIXED_CATEGORIES if category_budget_type == "고정비" else LIVING_CATEGORIES
    category_choice = st.selectbox("편집할 카테고리", category_options, key="category_budget_choice")
    current_category_budget = get_category_budgets(month).get((category_budget_type, category_choice), 0)
    category_amount = st.number_input(
        f"{category_choice} 월 예산 (원)",
        min_value=0,
        step=10000,
        value=int(current_category_budget),
        key=f"category_amount_{month}_{category_budget_type}_{category_choice}",
        help="0원을 저장하면 해당 카테고리의 세부 예산 설정을 삭제합니다.",
    )
    if st.button("세부 예산 저장", type="primary", use_container_width=True):
        if int(category_amount) == 0:
            delete_category_budget(month, category_budget_type, category_choice)
            st.success(f"{category_choice} 세부 예산 설정을 해제했어요.")
        else:
            save_category_budget(month, category_budget_type, category_choice, int(category_amount))
            st.success(f"{category_choice} 월 예산을 {money(category_amount)}으로 저장했어요.")
        st.rerun()

    saved_category_budgets = get_category_budgets(month)
    if saved_category_budgets:
        st.markdown("**현재 설정된 세부 예산**")
        for (saved_type, saved_category), saved_amount in sorted(saved_category_budgets.items()):
            st.write(f"- {saved_type} · {saved_category}: **{money(saved_amount)}**")

    st.divider()
    st.subheader("거래 내역 관리")
    all_df = load_transactions()
    if all_df.empty:
        st.caption("삭제할 거래 내역이 없습니다.")
    else:
        labels = {
            int(r["id"]): f'{r["날짜"]} · {r["사용처"]} · {money(r["실제 금액"])}'
            for _, r in all_df.iterrows()
        }
        selected_id = st.selectbox(
            "삭제할 거래 선택", list(labels.keys()), format_func=lambda x: labels[x]
        )
        if st.button("선택한 거래 삭제", type="secondary"):
            conn.execute("DELETE FROM transactions WHERE id = ?", (int(selected_id),))
            conn.commit()
            st.success("거래를 삭제했어요.")
            st.rerun()

    if not all_df.empty:
        csv = all_df.drop(columns=["id"]).to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "전체 거래 CSV 다운로드",
            data=csv,
            file_name="my_money_transactions.csv",
            mime="text/csv",
            use_container_width=True,
        )

st.divider()
st.caption(
    "MY MONEY 초기 버전 · 개인용 가계부 | 현재 SQLite 로컬 저장 방식입니다. 세부 카테고리 예산 편집 기능을 포함합니다. "
    "온라인 배포 전에는 Supabase 등 영구 데이터베이스 연결과 접근 보호 설정이 필요합니다."
)
