import calendar
from datetime import date, datetime
import io

import pandas as pd
import streamlit as st
from supabase import create_client

# MY MONEY - 멀티유저 AI 가계부 기본 버전
# Supabase Auth + 사용자별 RLS 데이터 저장
# Streamlit Community Cloud 배포 시 App settings > Secrets에 아래 형식으로 입력:
#
# [supabase]
# url = "https://YOUR_PROJECT_REF.supabase.co"
# anon_key = "YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY"
#
# service_role 키는 절대 사용하지 마세요.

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
        color: white; padding: 1.35rem; border-radius: 22px; margin: .25rem 0 1rem 0;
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
    </style>
    """,
    unsafe_allow_html=True,
)

FIXED_CATEGORIES = ["보험", "주택담보대출", "관리비", "통신비", "저축·투자", "정기구독", "기타 고정비"]
LIVING_CATEGORIES = ["식비", "카페·간식", "쇼핑", "교통", "의료", "반려동물", "문화·여가", "여행", "경조사", "기타 생활비"]
INCOME_CATEGORIES = ["급여", "상여금", "용돈", "환급", "기타 수입"]
PAYMENT_METHODS = ["일반 결제", "온누리상품권", "광주상생카드", "현금", "체크카드", "신용카드", "계좌이체", "기타"]
DISCOUNT_RATES = {"온누리상품권": 0.07, "광주상생카드": 0.10}


def money(value):
    return f"{int(round(value or 0)):,}원"


def get_supabase_config():
    try:
        url = st.secrets["supabase"]["url"].strip()
        key = st.secrets["supabase"]["anon_key"].strip()
        if not url or not key:
            raise ValueError("Supabase URL 또는 anon/publishable key가 비어 있습니다.")
        return url, key
    except Exception as exc:
        st.error("Supabase 연결 설정을 찾을 수 없어요. Streamlit Cloud의 App settings → Secrets에 설정을 입력해 주세요.")
        st.code('[supabase]\nurl = "https://프로젝트ID.supabase.co"\nanon_key = "Supabase의 publishable 또는 anon key"')
        st.caption("service_role 비밀키는 입력하지 마세요.")
        st.stop()


def make_client():
    url, key = get_supabase_config()
    return create_client(url, key)


def persist_auth_session(client, auth_response):
    session = getattr(auth_response, "session", None)
    user = getattr(auth_response, "user", None)
    if session:
        st.session_state["access_token"] = session.access_token
        st.session_state["refresh_token"] = session.refresh_token
        st.session_state["user_id"] = user.id if user else session.user.id
        st.session_state["user_email"] = user.email if user else session.user.email
        return True
    return False


def restore_auth_session(client):
    access = st.session_state.get("access_token")
    refresh = st.session_state.get("refresh_token")
    if not access or not refresh:
        return False
    try:
        response = client.auth.set_session(access, refresh)
        session = getattr(response, "session", None)
        user = getattr(response, "user", None)
        if session:
            st.session_state["access_token"] = session.access_token
            st.session_state["refresh_token"] = session.refresh_token
        if user:
            st.session_state["user_id"] = user.id
            st.session_state["user_email"] = user.email
        return bool(st.session_state.get("user_id"))
    except Exception:
        for key in ("access_token", "refresh_token", "user_id", "user_email"):
            st.session_state.pop(key, None)
        return False


def save_latest_session(client):
    try:
        session = client.auth.get_session()
        if session:
            st.session_state["access_token"] = session.access_token
            st.session_state["refresh_token"] = session.refresh_token
    except Exception:
        pass


def auth_screen(client):
    st.markdown(
        """
        <div class="hero">
          <div class="hero-kicker">MY MONEY</div>
          <div style="font-size:1.55rem;font-weight:800;">나만의 AI 가계부</div>
          <div style="opacity:.85;">가입하고 나만의 재정 관리를 시작하세요.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    login_tab, signup_tab = st.tabs(["로그인", "회원가입"])

    with login_tab:
        with st.form("login_form"):
            email = st.text_input("이메일", placeholder="name@example.com")
            password = st.text_input("비밀번호", type="password")
            submitted = st.form_submit_button("로그인", type="primary", use_container_width=True)
        if submitted:
            try:
                response = client.auth.sign_in_with_password({"email": email.strip(), "password": password})
                if persist_auth_session(client, response):
                    st.success("로그인 성공!")
                    st.rerun()
                st.error("로그인 세션을 만들지 못했어요. 이메일 인증 여부를 확인해 주세요.")
            except Exception as exc:
                st.error(f"로그인에 실패했어요. 이메일과 비밀번호를 확인해 주세요. ({exc})")

    with signup_tab:
        with st.form("signup_form"):
            display_name = st.text_input("표시 이름", placeholder="내 이름 또는 별명")
            email_new = st.text_input("이메일", placeholder="name@example.com", key="signup_email")
            password_new = st.text_input("비밀번호", type="password", key="signup_password")
            password_confirm = st.text_input("비밀번호 확인", type="password")
            submitted_new = st.form_submit_button("회원가입", type="primary", use_container_width=True)
        if submitted_new:
            if not email_new.strip() or not password_new:
                st.error("이메일과 비밀번호를 입력해 주세요.")
            elif password_new != password_confirm:
                st.error("비밀번호가 서로 일치하지 않아요.")
            elif len(password_new) < 8:
                st.error("비밀번호는 8자 이상으로 설정해 주세요.")
            else:
                try:
                    response = client.auth.sign_up({
                        "email": email_new.strip(),
                        "password": password_new,
                        "options": {"data": {"display_name": display_name.strip()}},
                    })
                    if persist_auth_session(client, response):
                        st.success("회원가입 및 로그인 성공!")
                        st.rerun()
                    else:
                        st.success("회원가입 요청을 완료했어요. 이메일 인증 링크를 확인한 뒤 로그인해 주세요.")
                except Exception as exc:
                    st.error(f"회원가입에 실패했어요. 입력 내용을 확인해 주세요. ({exc})")

    st.caption("각 계정의 가계부 데이터는 서로 분리되어 저장됩니다.")


def fetch_month_data(client, user_id, month):
    year, mon = map(int, month.split("-"))
    last_day = calendar.monthrange(year, mon)[1]
    tx_response = (
        client.table("transactions")
        .select("*")
        .eq("user_id", user_id)
        .gte("tx_date", f"{month}-01")
        .lte("tx_date", f"{month}-{last_day:02d}")
        .order("tx_date", desc=True)
        .order("id", desc=True)
        .execute()
    )
    budget_response = (
        client.table("budgets")
        .select("*")
        .eq("user_id", user_id)
        .eq("month", month)
        .limit(1)
        .execute()
    )
    category_response = (
        client.table("category_budgets")
        .select("*")
        .eq("user_id", user_id)
        .eq("month", month)
        .execute()
    )
    return tx_response.data or [], (budget_response.data or []), (category_response.data or [])


def save_profile_if_needed(client, user_id):
    try:
        client.table("profiles").upsert(
            {"user_id": user_id, "display_name": st.session_state.get("display_name", "")},
            on_conflict="user_id",
        ).execute()
    except Exception:
        # 프로필 저장 실패가 핵심 가계부 기능을 막지 않도록 합니다.
        pass


def main_app(client, user_id):
    email = st.session_state.get("user_email", "")
    today = date.today()
    current_month = today.strftime("%Y-%m")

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
    with st.sidebar:
        st.write("**로그인 계정**")
        st.caption(email)
        if st.button("로그아웃", use_container_width=True):
            try:
                client.auth.sign_out()
            finally:
                for key in ("access_token", "refresh_token", "user_id", "user_email", "display_name"):
                    st.session_state.pop(key, None)
            st.rerun()

    month = st.text_input("조회 월 (YYYY-MM)", value=current_month, max_chars=7)
    if len(month) != 7 or month[4] != "-" or not month[:4].isdigit() or not month[5:].isdigit() or not 1 <= int(month[5:]) <= 12:
        st.warning("조회 월은 2026-12 형식으로 입력해 주세요.")
        month = current_month

    try:
        transactions, budget_rows, category_rows = fetch_month_data(client, user_id, month)
    except Exception as exc:
        st.error(f"데이터를 불러오지 못했어요: {exc}")
        st.stop()

    budget = budget_rows[0] if budget_rows else {}
    fixed_budget = int(budget.get("fixed_budget", 2_003_155))
    living_budget = int(budget.get("living_budget", 596_845))
    category_budget_map = {
        (row["budget_type"], row["category"]): int(row["amount"])
        for row in category_rows
    }

    df = pd.DataFrame(transactions)
    if df.empty:
        expenses = pd.DataFrame()
        incomes = pd.DataFrame()
    else:
        expenses = df[df["tx_type"] == "지출"].copy()
        incomes = df[df["tx_type"] == "수입"].copy()

    fixed_spent = int(expenses.loc[expenses["budget_type"] == "고정비", "net_amount"].sum()) if not expenses.empty else 0
    living_spent = int(expenses.loc[expenses["budget_type"] == "생활비", "net_amount"].sum()) if not expenses.empty else 0
    total_spent = fixed_spent + living_spent
    total_income = int(incomes["net_amount"].sum()) if not incomes.empty else 0
    saved_discount = int(expenses["discount_amount"].sum()) if not expenses.empty else 0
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

    col1, col2 = st.columns(2)
    with col1:
        st.markdown(
            f'<div class="metric-card"><div class="metric-label">고정비 잔액</div>'
            f'<div class="metric-value">{money(fixed_left)}</div>'
            f'<div class="muted">사용 {money(fixed_spent)} / 예산 {money(fixed_budget)}</div></div>',
            unsafe_allow_html=True,
        )
        st.progress(min(max(fixed_spent / fixed_budget, 0), 1) if fixed_budget > 0 else 0)
    with col2:
        st.markdown(
            f'<div class="metric-card"><div class="metric-label">생활비 잔액</div>'
            f'<div class="metric-value">{money(living_left)}</div>'
            f'<div class="muted">사용 {money(living_spent)} / 예산 {money(living_budget)}</div></div>',
            unsafe_allow_html=True,
        )
        st.progress(min(max(living_spent / living_budget, 0), 1) if living_budget > 0 else 0)

    with st.expander("세부 카테고리 예산 현황 보기"):
        if not category_budget_map:
            st.caption("설정 메뉴에서 보험료, 식비 등의 세부 예산을 입력할 수 있어요.")
        else:
            for budget_type, category_list in [("고정비", FIXED_CATEGORIES), ("생활비", LIVING_CATEGORIES)]:
                configured = [(cat, category_budget_map[(budget_type, cat)]) for cat in category_list if (budget_type, cat) in category_budget_map]
                if configured:
                    st.markdown(f"**{budget_type}**")
                    for cat, cat_budget in configured:
                        cat_spent = int(expenses.loc[(expenses["budget_type"] == budget_type) & (expenses["category"] == cat), "net_amount"].sum()) if not expenses.empty else 0
                        st.caption(f"{cat} · 사용 {money(cat_spent)} / 예산 {money(cat_budget)} / 잔액 {money(cat_budget-cat_spent)}")
                        st.progress(min(max(cat_spent / cat_budget, 0), 1) if cat_budget > 0 else 0)

    tab_home, tab_add, tab_stats, tab_ai, tab_settings = st.tabs(
        ["🏠 홈", "➕ 거래 입력", "📊 통계", "✨ AI 코치", "⚙️ 설정"]
    )

    with tab_home:
        st.subheader("최근 거래 내역")
        if df.empty:
            st.info("아직 기록된 거래가 없어요. 거래 입력에서 첫 거래를 추가해 보세요.")
        else:
            recent = df.head(10).copy()
            recent["금액"] = recent.apply(
                lambda row: ("+" if row["tx_type"] == "수입" else "-") + money(row["net_amount"]),
                axis=1,
            )
            st.dataframe(
                recent[["tx_date", "merchant", "category", "budget_type", "payment_method", "금액"]]
                .rename(columns={"tx_date": "날짜", "merchant": "사용처", "category": "카테고리", "budget_type": "예산구분", "payment_method": "결제수단"}),
                use_container_width=True,
                hide_index=True,
            )

    with tab_add:
        st.subheader("새 거래 기록")
        with st.form("transaction_form", clear_on_submit=True):
            tx_type = st.radio("거래 종류", ["지출", "수입"], horizontal=True)
            tx_date = st.date_input("날짜", value=today)
            gross = st.number_input("금액 (할인 전 금액)", min_value=1, step=1000, value=10000)
            merchant = st.text_input("사용처 / 거래처", placeholder="예: 마트, 보험료, 급여")
            if tx_type == "지출":
                budget_type = st.radio("예산 구분", ["생활비", "고정비"], horizontal=True)
                categories = FIXED_CATEGORIES if budget_type == "고정비" else LIVING_CATEGORIES
                category = st.selectbox("카테고리", categories)
                payment = st.selectbox("결제 수단", PAYMENT_METHODS)
                rate = DISCOUNT_RATES.get(payment, 0.0)
                discount = int(round(gross * rate))
                net = int(gross - discount)
                st.info(f"할인율 {rate:.0%} · 할인액 {money(discount)} · 실제 부담액 {money(net)}")
            else:
                budget_type = None
                category = st.selectbox("수입 카테고리", INCOME_CATEGORIES)
                payment = st.selectbox("입금 수단", ["계좌이체", "현금", "기타"])
                rate, discount, net = 0.0, 0, int(gross)
                st.caption("수입은 고정비·생활비 예산에서 차감하지 않습니다.")
            memo = st.text_input("메모 (선택)")
            submitted = st.form_submit_button("기록 저장하기", type="primary", use_container_width=True)

        if submitted:
            if not merchant.strip():
                st.error("사용처 또는 거래처를 입력해 주세요.")
            else:
                try:
                    client.table("transactions").insert({
                        "user_id": user_id,
                        "tx_date": tx_date.isoformat(),
                        "tx_type": tx_type,
                        "budget_type": budget_type,
                        "category": category,
                        "merchant": merchant.strip(),
                        "gross_amount": int(gross),
                        "discount_rate": float(rate),
                        "discount_amount": int(discount),
                        "net_amount": int(net),
                        "payment_method": payment,
                        "memo": memo.strip(),
                    }).execute()
                    st.success("거래를 안전하게 저장했어요!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"거래 저장에 실패했어요: {exc}")

    with tab_stats:
        st.subheader("소비 통계")
        if expenses.empty:
            st.info("지출 내역이 쌓이면 통계를 보여드릴게요.")
        else:
            category_totals = expenses.groupby("category")["net_amount"].sum().sort_values(ascending=False)
            st.write("카테고리별 지출")
            st.bar_chart(category_totals)
            st.write("고정비와 생활비 비교")
            st.bar_chart(pd.Series({"고정비": fixed_spent, "생활비": living_spent}))
            st.metric("이번 달 할인 절약액", money(saved_discount))
            st.metric("할인 전 구매 금액", money(int(expenses["gross_amount"].sum())))

    with tab_ai:
        st.subheader("✨ AI 재정 코치")
        st.info("현재는 기본 규칙형 피드백입니다. 실제 생성형 AI 연결은 다음 단계에서 진행해요.")
        st.write(f"이번 달 지출은 {money(total_spent)}, 수입은 {money(total_income)}이에요.")
        if fixed_left < 0:
            st.warning(f"고정비 예산을 {money(-fixed_left)} 초과했어요.")
        if living_left < 0:
            st.warning(f"생활비 예산을 {money(-living_left)} 초과했어요.")
        elif living_left < 100_000:
            st.warning("생활비 잔액이 10만 원 미만이에요. 남은 기간 지출을 점검해 보세요.")
        if saved_discount:
            st.success(f"할인으로 {money(saved_discount)}을 절약했어요.")
        if not expenses.empty:
            totals = expenses.groupby("category")["net_amount"].sum()
            st.write(f"가장 많이 지출한 카테고리는 **{totals.idxmax()}**이며 {money(totals.max())}이에요.")

    with tab_settings:
        st.subheader("월 예산 설정")
        st.caption(f"{month} 예산을 설정합니다.")
        with st.form("budget_form"):
            new_fixed = st.number_input("월 고정비 예산", min_value=0, step=10000, value=fixed_budget)
            new_living = st.number_input("월 생활비 예산", min_value=0, step=10000, value=living_budget)
            budget_submit = st.form_submit_button("예산 저장", type="primary", use_container_width=True)
        if budget_submit:
            try:
                client.table("budgets").upsert({
                    "user_id": user_id,
                    "month": month,
                    "fixed_budget": int(new_fixed),
                    "living_budget": int(new_living),
                }, on_conflict="user_id,month").execute()
                st.success("예산을 저장했어요.")
                st.rerun()
            except Exception as exc:
                st.error(f"예산 저장에 실패했어요: {exc}")

        st.divider()
        st.subheader("세부 카테고리 예산 편집")
        category_budget_type = st.radio("예산 종류", ["고정비", "생활비"], horizontal=True)
        category_options = FIXED_CATEGORIES if category_budget_type == "고정비" else LIVING_CATEGORIES
        category_choice = st.selectbox("편집할 카테고리", category_options)
        current_category_budget = category_budget_map.get((category_budget_type, category_choice), 0)
        category_amount = st.number_input("월 예산 (원)", min_value=0, step=10000, value=int(current_category_budget))
        if st.button("세부 예산 저장", type="primary", use_container_width=True):
            try:
                if int(category_amount) == 0:
                    client.table("category_budgets").delete().eq("user_id", user_id).eq("month", month).eq("budget_type", category_budget_type).eq("category", category_choice).execute()
                    st.success("세부 예산 설정을 삭제했어요.")
                else:
                    client.table("category_budgets").upsert({
                        "user_id": user_id,
                        "month": month,
                        "budget_type": category_budget_type,
                        "category": category_choice,
                        "amount": int(category_amount),
                    }, on_conflict="user_id,month,budget_type,category").execute()
                    st.success("세부 예산을 저장했어요.")
                st.rerun()
            except Exception as exc:
                st.error(f"세부 예산 저장에 실패했어요: {exc}")

        st.divider()
        st.subheader("거래 내역 관리")
        if not df.empty:
            options = {
                int(row["id"]): f'{row["tx_date"]} · {row["merchant"]} · {money(row["net_amount"])}'
                for row in transactions
            }
            selected_id = st.selectbox("삭제할 거래 선택", list(options.keys()), format_func=lambda x: options[x])
            if st.button("선택한 거래 삭제"):
                try:
                    client.table("transactions").delete().eq("id", int(selected_id)).eq("user_id", user_id).execute()
                    st.success("거래를 삭제했어요.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"삭제에 실패했어요: {exc}")
            csv_df = pd.DataFrame(transactions).drop(columns=["user_id"], errors="ignore")
            csv_bytes = csv_df.to_csv(index=False).encode("utf-8-sig")
            st.download_button("이번 달 거래 CSV 다운로드", csv_bytes, "my_money_transactions.csv", "text/csv", use_container_width=True)
        else:
            st.caption("이번 달 거래 내역이 없습니다.")

    st.divider()
    st.caption("MY MONEY · Supabase 클라우드 저장 · 사용자별 데이터 분리")


def main():
    try:
        client = make_client()
    except Exception as exc:
        st.error(f"Supabase 클라이언트를 초기화하지 못했어요: {exc}")
        st.stop()

    if "access_token" not in st.session_state:
        st.markdown(
            """
            <div class="hero">
              <div class="hero-kicker">MY MONEY</div>
              <div style="font-size:1.55rem;font-weight:800;">나만의 AI 가계부</div>
              <div style="opacity:.85;">나의 소비를 기록하고, 나의 예산을 관리하세요.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        auth_screen(client)
        return

    if not restore_auth_session(client):
        st.warning("로그인 세션이 만료되었어요. 다시 로그인해 주세요.")
        auth_screen(client)
        return

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.error("사용자 정보를 확인할 수 없어요. 다시 로그인해 주세요.")
        return

    save_profile_if_needed(client, user_id)
    main_app(client, user_id)


if __name__ == "__main__":
    main()
