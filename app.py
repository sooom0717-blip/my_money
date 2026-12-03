import calendar
from datetime import date
import json

import pandas as pd
import streamlit as st
from supabase import create_client
from openai import OpenAI

st.set_page_config(page_title="MY MONEY", page_icon="💚", layout="centered")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] {font-family:'Noto Sans KR',sans-serif;}
.stApp {background:#f7f5eb;}
.hero {background:linear-gradient(135deg,#174b37,#0d3829);color:white;padding:1.25rem;border-radius:20px;margin:.2rem 0 1rem;}
.metric {background:#fffef8;border:1px solid #e8e4d5;border-radius:16px;padding:1rem;}
.stButton>button[kind="primary"] {background:#174b37;border-color:#174b37;}
</style>
""", unsafe_allow_html=True)

DEFAULT_CATEGORIES = [
    ("보험", "고정비"), ("주택담보대출", "고정비"), ("관리비", "고정비"),
    ("통신비", "고정비"), ("저축·투자", "고정비"), ("정기구독", "고정비"),
    ("기타 고정비", "고정비"), ("식비", "생활비"), ("카페·간식", "생활비"),
    ("쇼핑", "생활비"), ("교통", "생활비"), ("의료", "생활비"),
    ("반려동물", "생활비"), ("문화·여가", "생활비"), ("여행", "생활비"),
    ("경조사", "생활비"), ("기타 생활비", "생활비")
]
PAYMENT_METHODS = ["일반 결제", "온누리상품권", "광주상생카드", "현금", "체크카드", "신용카드", "계좌이체", "기타"]
DISCOUNT_RATES = {"온누리상품권": 0.07, "광주상생카드": 0.10}

def won(v):
    return f"{int(round(v or 0)):,}원"

def supabase_client():
    url = st.secrets["supabase"]["url"].strip()
    key = st.secrets["supabase"]["anon_key"].strip()
    return create_client(url, key)

def set_session(resp):
    sess, user = getattr(resp, "session", None), getattr(resp, "user", None)
    if not sess:
        return False
    st.session_state.access_token = sess.access_token
    st.session_state.refresh_token = sess.refresh_token
    st.session_state.user_id = user.id if user else sess.user.id
    st.session_state.user_email = user.email if user else sess.user.email
    return True

def restore_session(client):
    try:
        if not st.session_state.get("access_token") or not st.session_state.get("refresh_token"):
            return False
        resp = client.auth.set_session(st.session_state.access_token, st.session_state.refresh_token)
        sess, user = getattr(resp, "session", None), getattr(resp, "user", None)
        if sess:
            st.session_state.access_token, st.session_state.refresh_token = sess.access_token, sess.refresh_token
        if user:
            st.session_state.user_id, st.session_state.user_email = user.id, user.email
        return bool(st.session_state.get("user_id"))
    except Exception:
        for k in ("access_token", "refresh_token", "user_id", "user_email"):
            st.session_state.pop(k, None)
        return False

def auth_page(client):
    st.markdown('<div class="hero"><b>MY MONEY</b><h2>나만의 지출 관리</h2>가입하고 나만의 가계부를 시작해요.</div>', unsafe_allow_html=True)
    a, b = st.tabs(["로그인", "회원가입"])
    with a:
        with st.form("login"):
            email = st.text_input("이메일")
            pw = st.text_input("비밀번호", type="password")
            ok = st.form_submit_button("로그인", type="primary", use_container_width=True)
        if ok:
            try:
                if set_session(client.auth.sign_in_with_password({"email":email.strip(),"password":pw})):
                    st.rerun()
                st.error("이메일 인증 후 다시 로그인해 주세요.")
            except Exception:
                st.error("로그인에 실패했어요. 이메일과 비밀번호를 확인해 주세요.")
    with b:
        with st.form("signup"):
            name = st.text_input("표시 이름(선택)")
            email2 = st.text_input("이메일", key="signup_email")
            pw2 = st.text_input("비밀번호(8자 이상)", type="password", key="signup_pw")
            pw3 = st.text_input("비밀번호 확인", type="password")
            ok2 = st.form_submit_button("회원가입", type="primary", use_container_width=True)
        if ok2:
            if len(pw2) < 8 or pw2 != pw3 or not email2.strip():
                st.error("이메일을 입력하고, 비밀번호를 8자 이상으로 동일하게 입력해 주세요.")
            else:
                try:
                    res = client.auth.sign_up({"email":email2.strip(),"password":pw2,"options":{"data":{"display_name":name.strip()}}})
                    if set_session(res):
                        st.rerun()
                    st.success("가입 요청 완료! 이메일 인증 링크를 확인한 뒤 로그인해 주세요.")
                except Exception as e:
                    st.error(f"회원가입 실패: {e}")
    st.caption("계정별 데이터는 서로 분리되어 저장됩니다.")

def load_categories(client, uid):
    rows = client.table("user_categories").select("*").eq("user_id",uid).order("created_at").execute().data or []
    if not rows:
        seed = [{"user_id":uid,"name":n,"budget_type":t} for n,t in DEFAULT_CATEGORIES]
        try:
            client.table("user_categories").insert(seed).execute()
            rows = client.table("user_categories").select("*").eq("user_id",uid).order("created_at").execute().data or []
        except Exception:
            st.error("카테고리 테이블 설정이 필요해요. 함께 제공한 SQL을 Supabase에서 먼저 실행해 주세요.")
            st.stop()
    return rows

def month_data(client, uid, month):
    last = calendar.monthrange(int(month[:4]), int(month[5:]))[1]
    tx = client.table("transactions").select("*").eq("user_id",uid).gte("tx_date",f"{month}-01").lte("tx_date",f"{month}-{last:02d}").order("tx_date",desc=True).execute().data or []
    bud = client.table("budgets").select("*").eq("user_id",uid).eq("month",month).limit(1).execute().data or []
    cb = client.table("category_budgets").select("*").eq("user_id",uid).eq("month",month).execute().data or []
    return tx, (bud[0] if bud else {}), cb

def coach_text(api_key, model, prompt, fallback):
    if not api_key:
        return fallback + "\n\n(실제 생성형 AI를 사용하려면 Streamlit Secrets에 OPENAI_API_KEY를 추가해 주세요.)"
    try:
        client = OpenAI(api_key=api_key)
        result = client.responses.create(model=model, instructions=(
            "너는 MY MONEY의 친근하고 다정한 재정 코치야. 한국어 반말로 자연스럽게 말해. "
            "매번 3~4문장으로, 먼저 사실을 짚고 왜 그런지 설명한 뒤 부담스럽지 않은 실천 조언을 해. "
            "합리적인 소비는 칭찬하고 과도하게 꾸짖지 마. 제공된 숫자만 근거로 삼고 모르는 사실은 추측하지 마. "
            "투자·대출·세금에 대해 단정적 전문 조언을 하지 마."
        ), input=prompt, max_output_tokens=350)
        return result.output_text.strip() or fallback
    except Exception as e:
        return fallback + f"\n\nAI 연결에 실패했어. API 설정을 확인해 줘. ({type(e).__name__})"

def fallback_feedback(desc, amount, category, total, budget, spent, discount):
    if discount:
        return f"오, 이번 결제는 할인으로 {won(discount)} 아꼈네! 실제 부담액 기준으로 기록했어. {category} 지출 누계는 {won(spent)}이고 예산 {won(budget)}과 비교하면서 보면 좋아. 이런 할인은 잘 활용하되, 할인 때문에 원래 계획에 없던 소비가 늘지만 않게 살펴보자."
    if budget > 0 and spent > budget:
        return f"이번 {desc} 지출까지 반영하니 {category} 예산을 {won(spent-budget)} 넘겼어. 그렇다고 이번 한 번의 소비만으로 실패라고 볼 필요는 없어. 다음 지출을 결정하기 전에 이번 달 남은 기간에 꼭 필요한 항목부터 확인해 보자. 다른 카테고리 예산에 여유가 있는지도 같이 살펴보면 좋아."
    if budget > 0:
        return f"{desc} 지출 기록 완료! {category} 누계는 {won(spent)}으로 예산 {won(budget)}의 약 {spent/budget*100:.0f}%를 사용했어. 지금처럼 기록을 남기면 어디에 돈이 쓰이는지 파악하기 쉬워져. 남은 예산 {won(max(0,budget-spent))}을 기준으로 다음 소비를 계획해 보자."
    return f"{desc} 지출 잘 기록했어! {category} 누계는 {won(spent)}이야. 아직 이 카테고리 예산을 정하지 않았다면 한두 달 소비 흐름을 본 뒤 현실적인 금액으로 설정해도 좋아. 기록을 꾸준히 쌓는 것부터 아주 잘하고 있어."

def main_app(client, uid):
    today = date.today()
    month = st.text_input("조회 월 (YYYY-MM)", today.strftime("%Y-%m"), max_chars=7)
    if len(month)!=7 or month[4]!="-" or not month[:4].isdigit() or not month[5:].isdigit() or not 1<=int(month[5:])<=12:
        st.warning("2026-12 형식으로 입력해 주세요.")
        month=today.strftime("%Y-%m")
    categories = load_categories(client,uid)
    tx, budget_row, cb_rows = month_data(client,uid,month)
    df = pd.DataFrame(tx)
    expenses = df.copy() if not df.empty else pd.DataFrame()
    if not expenses.empty:
        expenses = expenses[expenses["tx_type"]=="지출"].copy()
    fixed_budget = int(budget_row.get("fixed_budget",0))
    living_budget = int(budget_row.get("living_budget",0))
    fixed_spent = int(expenses.loc[expenses.budget_type=="고정비","net_amount"].sum()) if not expenses.empty else 0
    living_spent = int(expenses.loc[expenses.budget_type=="생활비","net_amount"].sum()) if not expenses.empty else 0
    total = fixed_spent + living_spent
    discount_total = int(expenses.discount_amount.sum()) if not expenses.empty and "discount_amount" in expenses else 0
    cat_budgets = {(x["budget_type"],x["category"]):int(x["amount"]) for x in cb_rows}
    st.markdown(f'<div class="hero"><b>MY MONEY</b><div style="font-size:.9rem">이번 달 총지출</div><div style="font-size:2rem;font-weight:800">{won(total)}</div><div>할인 절약 {won(discount_total)}</div></div>',unsafe_allow_html=True)
    c1,c2=st.columns(2)
    with c1:
        st.markdown(f'<div class="metric">고정비 잔액<br><b>{won(fixed_budget-fixed_spent)}</b><br><small>사용 {won(fixed_spent)} / 예산 {won(fixed_budget)}</small></div>',unsafe_allow_html=True)
        st.progress(min(fixed_spent/fixed_budget,1) if fixed_budget else 0)
    with c2:
        st.markdown(f'<div class="metric">생활비 잔액<br><b>{won(living_budget-living_spent)}</b><br><small>사용 {won(living_spent)} / 예산 {won(living_budget)}</small></div>',unsafe_allow_html=True)
        st.progress(min(living_spent/living_budget,1) if living_budget else 0)

    if st.session_state.get("last_feedback"):
        st.markdown("#### 💬 방금 기록한 지출에 대한 한마디")
        st.info(st.session_state.last_feedback)
        if st.button("피드백 닫기", key="close_last_feedback"):
            st.session_state.pop("last_feedback", None)
            st.rerun()

    home, add, stats, ai, settings = st.tabs(["🏠 홈","➕ 지출 입력","📊 통계","✨ AI 코치","⚙️ 설정"])
    with home:
        st.subheader("최근 지출")
        if expenses.empty: st.info("아직 지출 기록이 없어. 첫 지출을 추가해 봐!")
        else:
            show=expenses.head(15).copy()
            show["금액"]=show.net_amount.map(won)
            show["지출 내용"]=show.get("description",pd.Series([""]*len(show),index=show.index)).fillna("")
            show["사용처"]=show.get("merchant",pd.Series([""]*len(show),index=show.index)).fillna("")
            st.dataframe(show[["tx_date","description","merchant","category","budget_type","payment_method","금액"]].rename(columns={"tx_date":"날짜","description":"지출 내용","merchant":"사용처","category":"카테고리","budget_type":"예산 구분","payment_method":"결제 수단"}),use_container_width=True,hide_index=True)
        with st.expander("카테고리별 예산 현황"):
            for typ in ("고정비","생활비"):
                st.markdown(f"**{typ}**")
                for cat in [x["name"] for x in categories if x["budget_type"]==typ]:
                    b=cat_budgets.get((typ,cat),0)
                    s=int(expenses.loc[(expenses.budget_type==typ)&(expenses.category==cat),"net_amount"].sum()) if not expenses.empty else 0
                    if b:
                        st.caption(f"{cat} · {won(s)} / {won(b)} · 잔액 {won(b-s)}")
                        st.progress(min(s/b,1) if b else 0)
    with add:
        st.subheader("새 지출 기록")
        with st.form("expense_form",clear_on_submit=True):
            txdate=st.date_input("날짜",today)
            description=st.text_input("지출 내용",placeholder="예: 강아지 사료 구매")
            merchant=st.text_input("사용처 (선택)",placeholder="예: 쿠팡, 마트, 병원")
            amount=st.number_input("결제 금액 (할인 전)",min_value=1,step=1000,value=10000)
            typ=st.radio("예산 구분",["생활비","고정비"],horizontal=True)
            opts=[x["name"] for x in categories if x["budget_type"]==typ]
            cat=st.selectbox("카테고리",opts if opts else ["카테고리 없음"])
            payment=st.selectbox("결제 수단",PAYMENT_METHODS)
            rate=DISCOUNT_RATES.get(payment,0.0)
            disc=int(round(amount*rate)); net=int(amount-disc)
            st.info(f"할인율 {rate:.0%} · 할인액 {won(disc)} · 실제 부담액 {won(net)}")
            memo=st.text_input("메모 (선택)")
            save=st.form_submit_button("지출 저장하기",type="primary",use_container_width=True)
        if save:
            if not description.strip():
                st.error("지출 내용을 입력해 줘.")
            else:
                try:
                    client.table("transactions").insert({"user_id":uid,"tx_date":txdate.isoformat(),"tx_type":"지출","budget_type":typ,"category":cat,"description":description.strip(),"merchant":merchant.strip() or None,"gross_amount":int(amount),"discount_rate":rate,"discount_amount":disc,"net_amount":net,"payment_method":payment,"memo":memo.strip()}).execute()
                    new_spent=int(expenses.loc[(expenses.budget_type==typ)&(expenses.category==cat),"net_amount"].sum())+net if not expenses.empty else net
                    cb=cat_budgets.get((typ,cat),0)
                    fallback=fallback_feedback(description.strip(),net,cat,total+net,cb,new_spent,disc)
                    api_key=st.secrets.get("OPENAI_API_KEY","")
                    model=st.secrets.get("OPENAI_MODEL","gpt-5.5")
                    prompt=(f"방금 기록한 지출: 내용={description}, 사용처={merchant or '미입력'}, 실제 부담액={net}원, 할인액={disc}원, 카테고리={cat}({typ}). "
                            f"이번 달 총지출은 기록 전 {total}원, 기록 후 {total+net}원. 해당 카테고리 누계는 {new_spent}원, 카테고리 예산은 {cb if cb else '미설정'}원. "
                            "이 정보만으로 친구처럼 3~4문장 피드백을 해 줘.")
                    feedback=coach_text(api_key,model,prompt,fallback)
                    st.session_state.last_feedback=feedback
                    st.success("지출을 저장했어!")
                    st.rerun()
                except Exception as e:
                    st.error(f"저장에 실패했어: {e}")
    with stats:
        st.subheader("소비 통계")
        if expenses.empty: st.info("지출이 쌓이면 통계를 보여줄게.")
        else:
            totals=expenses.groupby("category").net_amount.sum().sort_values(ascending=False)
            st.write("카테고리별 지출")
            st.bar_chart(totals)
            st.write("고정비와 생활비")
            st.bar_chart(pd.Series({"고정비":fixed_spent,"생활비":living_spent}))
            st.metric("할인으로 아낀 금액",won(discount_total))
            st.metric("할인 전 결제 금액",won(int(expenses.gross_amount.sum())))
    with ai:
        st.subheader("✨ AI 재정 코치")
        st.caption("친근한 친구처럼, 숫자의 이유를 설명하고 실천 가능한 조언을 해 줄게.")
        if expenses.empty:
            st.info("이번 달 지출을 입력하면 분석할 수 있어.")
        else:
            totals=expenses.groupby("category").net_amount.sum().sort_values(ascending=False)
            category_lines="\n".join([f"- {k}: {int(v)}원" for k,v in totals.items()])
            prompt=(f"{month} 지출 분석. 총지출 {total}원, 고정비 {fixed_spent}원(예산 {fixed_budget}원), 생활비 {living_spent}원(예산 {living_budget}원), 할인 절약 {discount_total}원.\n카테고리별 지출:\n{category_lines}\n"
                    "이 데이터를 바탕으로 3~4문장으로 소비 패턴, 눈여겨볼 점, 다음 달 또는 남은 기간의 현실적인 조언을 해 줘. 수입이나 사용자가 제공하지 않은 정보는 추정하지 마.")
            if st.button("이번 달 소비 분석하기",type="primary",use_container_width=True):
                fallback=f"이번 달 지출은 {won(total)}이야. 가장 많이 쓴 분야는 {totals.idxmax()}({won(totals.max())})이고, 할인으로 {won(discount_total)}을 아꼈어. 고정비와 생활비 예산을 각각 비교하면서 다음 소비를 조절해 보자. 큰 지출 하나만 보기보다 반복되는 지출이 어디에 쌓이는지 확인하는 게 도움이 돼."
                st.session_state.monthly_coach=coach_text(st.secrets.get("OPENAI_API_KEY",""),st.secrets.get("OPENAI_MODEL","gpt-5.5"),prompt,fallback)
            if st.session_state.get("monthly_coach"): st.info(st.session_state.monthly_coach)
    with settings:
        st.subheader("월 예산 설정")
        with st.form("main_budget"):
            fb=st.number_input("월 고정비 예산",min_value=0,step=10000,value=fixed_budget)
            lb=st.number_input("월 생활비 예산",min_value=0,step=10000,value=living_budget)
            sb=st.form_submit_button("예산 저장",type="primary",use_container_width=True)
        if sb:
            client.table("budgets").upsert({"user_id":uid,"month":month,"fixed_budget":int(fb),"living_budget":int(lb)},on_conflict="user_id,month").execute()
            st.success("예산을 저장했어."); st.rerun()
        st.divider()
        st.subheader("카테고리 관리")
        with st.form("new_cat"):
            new_name=st.text_input("새 카테고리 이름")
            new_type=st.selectbox("예산 구분",["고정비","생활비"])
            add_cat=st.form_submit_button("카테고리 추가")
        if add_cat:
            if not new_name.strip(): st.error("카테고리 이름을 입력해 줘.")
            elif any(x["name"]==new_name.strip() for x in categories): st.error("이미 있는 카테고리야.")
            else:
                client.table("user_categories").insert({"user_id":uid,"name":new_name.strip(),"budget_type":new_type}).execute()
                st.success("카테고리를 추가했어."); st.rerun()
        for item in categories:
            with st.expander(f'{item["name"]} · {item["budget_type"]}'):
                with st.form(f'edit_cat_{item["id"]}'):
                    edited=st.text_input("이름",item["name"])
                    edited_type=st.selectbox("구분",["고정비","생활비"],index=0 if item["budget_type"]=="고정비" else 1)
                    c1,c2=st.columns(2)
                    update=c1.form_submit_button("수정")
                    delete=c2.form_submit_button("삭제")
                if update:
                    client.table("user_categories").update({"name":edited.strip(),"budget_type":edited_type}).eq("id",item["id"]).eq("user_id",uid).execute()
                    st.success("수정했어."); st.rerun()
                if delete:
                    used=client.table("transactions").select("id",count="exact").eq("user_id",uid).eq("category",item["name"]).limit(1).execute()
                    if used.count:
                        st.error("이 카테고리를 사용한 지출 내역이 있어. 거래 내역의 카테고리를 먼저 바꿔 줘.")
                    else:
                        client.table("user_categories").delete().eq("id",item["id"]).eq("user_id",uid).execute()
                        client.table("category_budgets").delete().eq("user_id",uid).eq("category",item["name"]).execute()
                        st.success("삭제했어."); st.rerun()
        st.divider()
        st.subheader("카테고리별 월 예산")
        bt=st.radio("예산 종류",["고정비","생활비"],horizontal=True,key="cat_budget_type")
        cats=[x["name"] for x in categories if x["budget_type"]==bt]
        if cats:
            selected=st.selectbox("카테고리",cats,key="cat_budget_name")
            current=cat_budgets.get((bt,selected),0)
            val=st.number_input("월 예산(원)",min_value=0,step=10000,value=current,key=f"cat_amt_{bt}_{selected}")
            if st.button("세부 예산 저장"):
                if val==0:
                    client.table("category_budgets").delete().eq("user_id",uid).eq("month",month).eq("budget_type",bt).eq("category",selected).execute()
                else:
                    client.table("category_budgets").upsert({"user_id":uid,"month":month,"budget_type":bt,"category":selected,"amount":int(val)},on_conflict="user_id,month,budget_type,category").execute()
                st.success("저장했어."); st.rerun()
        st.divider()
        st.subheader("지출 내역 관리")
        if not expenses.empty:
            labels={int(r["id"]):f'{r["tx_date"]} · {r.get("description") or r.get("merchant") or "지출"} · {won(r["net_amount"])}' for r in tx if r.get("tx_type")=="지출"}
            chosen=st.selectbox("삭제할 지출",list(labels),format_func=lambda x:labels[x])
            if st.button("선택한 지출 삭제"):
                client.table("transactions").delete().eq("id",chosen).eq("user_id",uid).execute()
                st.success("삭제했어."); st.rerun()
            csv=pd.DataFrame(tx).drop(columns=["user_id"],errors="ignore").to_csv(index=False).encode("utf-8-sig")
            st.download_button("이번 달 CSV 다운로드",csv,"my_money.csv","text/csv",use_container_width=True)
        else: st.caption("이번 달 지출 내역이 없어.")
    with st.sidebar:
        st.caption(st.session_state.get("user_email",""))
        if st.button("로그아웃",use_container_width=True):
            try: client.auth.sign_out()
            finally:
                for k in ("access_token","refresh_token","user_id","user_email"): st.session_state.pop(k,None)
            st.rerun()
    st.caption("MY MONEY · Supabase 사용자별 데이터 분리")

def main():
    try: client=supabase_client()
    except Exception:
        st.error("Supabase 연결 설정을 확인해 줘. Streamlit Secrets에 [supabase] url과 anon_key가 필요해.")
        st.code('[supabase]\nurl = "https://프로젝트ID.supabase.co"\nanon_key = "Supabase publishable 또는 anon key"')
        st.stop()
    if not st.session_state.get("access_token"):
        auth_page(client); return
    if not restore_session(client):
        st.warning("로그인 세션이 만료됐어. 다시 로그인해 줘.")
        auth_page(client); return
    main_app(client,st.session_state.user_id)

if __name__=="__main__":
    main()
