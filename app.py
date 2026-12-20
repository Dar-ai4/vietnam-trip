from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlencode
import hmac
import json
import copy

import streamlit as st
from store import (SEED, DemoStore, SheetsStore, add_item, append_record,
                   delete_record, import_plan, remove_item, replace_record,
                   set_favorite, set_item, set_top, update_fields)

BASE = Path(__file__).parent
st.set_page_config(page_title="Мой Вьетнам", page_icon="🇻🇳", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
.block-container{max-width:1180px;padding-top:1.75rem;padding-bottom:3rem}
[data-testid="stSidebar"]{background:#173e35}
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3,[data-testid="stSidebar"] p,[data-testid="stSidebar"] label{color:#eaf3ec}
[data-testid="stSidebar"] [role=radiogroup] label:hover{background:#2b5b4b;border-radius:8px}
[data-testid="stMetric"]{background:white;border:1px solid #e1e8e1;border-radius:14px;padding:14px}
[data-testid="stVerticalBlockBorderWrapper"]{border-radius:14px}
h1,h2,h3{letter-spacing:-.4px}
</style>""", unsafe_allow_html=True)

def cfg():
    try:
        return dict(st.secrets.get("database", {})), dict(st.secrets.get("app", {}))
    except FileNotFoundError:
        return {}, {}

db, app = cfg()
if bool(db) != bool(app):
    st.error("Настройте оба раздела secrets: database и app.")
    st.stop()
shared = bool(db and app)
if shared:
    token = str(app.get("share_token", ""))
    if len(token) < 32 or token.startswith("REPLACE_"):
        st.error("Настройте надежный ключ ссылки в настройках Streamlit.")
        st.stop()
    supplied = st.query_params.get("plan", "")
    if not isinstance(supplied, str) or not hmac.compare_digest(supplied.encode(), token.encode()):
        st.title("🇻🇳 Мой Вьетнам")
        st.info("Это закрытый план путешествия. Откройте полную ссылку, которую вам отправила организатор поездки.")
        st.stop()
    try:
        store = SheetsStore(db["url"], db["api_key"])
    except (ValueError, KeyError):
        st.error("Проверьте URL веб-приложения Apps Script и ключ API в Secrets.")
        st.stop()
else:
    store = DemoStore(st.session_state)

try:
    state, revision = store.read()
except Exception:
    st.error("Не удалось подключиться к общей базе. Проверьте URL скрипта, ключ API и доступность Google Таблицы. Данные не изменены.")
    st.stop()

def change(fn, message="Сохранено"):
    try:
        store.change(fn)
    except Exception:
        st.error("Изменения не сохранены. Проверьте соединение и попробуйте снова.")
        return
    st.session_state["flash"] = message
    reset_forms()
    st.rerun()

def reset_forms():
    st.session_state.pop("form_baseline", None)
    st.session_state["form_epoch"] = st.session_state.get("form_epoch", 0) + 1

def stats(kind):
    items = [x for a in state[kind].values() for x in a]
    return sum(bool(x["done"]) for x in items), len(items)

def progress(kind):
    done, total = stats(kind)
    st.progress(done / total if total else 0, text=f"{done} из {total} · {round(done / total * 100) if total else 0}%")

def fmt_money(n):
    return f"{n:,.2f}".replace(",", " ").replace(".", ",") + " " + state["currency"]

def nice_date(s):
    if not s:
        return "Не указано"
    try:
        return datetime.fromisoformat(s).strftime("%d.%m.%Y %H:%M") if "T" in s else date.fromisoformat(s).strftime("%d.%m.%Y")
    except ValueError:
        return str(s)

def remaining():
    try:
        return max(0, (date.fromisoformat(state["trip"]["depart"][:10]) - date.today()).days)
    except (KeyError, ValueError):
        return "—"

PAGES = ["🏠 Обзор", "✈️ Бронирования", "✅ Что взять", "📍 Что посмотреть", "🗓️ Маршрут", "🛍️ Покупки", "💰 Бюджет", "📝 Заметки", "⚙️ Общий доступ"]
with st.sidebar:
    st.title("🇻🇳 Мой Вьетнам")
    st.caption("Планировщик путешествия")
    page = st.radio("Раздел", PAGES, label_visibility="collapsed", key="nav", on_change=reset_forms)
    st.divider()
    if shared:
        st.caption("☁️ Общий план · версия " + str(revision))
        st.button("Обновить данные", use_container_width=True, help="Получить свежие изменения участников", on_click=reset_forms)
    else:
        st.caption("🧪 Локальный деморежим")
    st.caption("Изменения видны после обновления или следующего действия.")
if "form_baseline" not in st.session_state:
    st.session_state["form_baseline"] = copy.deepcopy(state)
baseline = st.session_state["form_baseline"]
epoch = str(st.session_state.get("form_epoch", 0))
if not shared:
    st.warning("Демонстрационный режим: данные хранятся только в этой сессии. Для совместного доступа настройте облачную базу и секреты.")
if "flash" in st.session_state:
    st.toast(st.session_state.pop("flash"), icon="✅")

if page == PAGES[0]:
    st.image(str(BASE / "hero.jpg"), use_container_width=True)
    st.title("Вьетнам ждёт!")
    st.caption("Соберите чемодан, сохраните брони и спланируйте приключение.")
    done, total = stats("packing")
    shop, shops = stats("shopping")
    for col, label, value in zip(st.columns(4), ("Дней до вылета", "Вещей собрано", "Избранные места", "Покупки"), (remaining(), f"{done}/{total}", len(state["saved"]), f"{shop}/{shops}")):
        col.metric(label, value)
    a, b = st.columns(2)
    with a.container(border=True):
        st.subheader("Собираем чемодан")
        progress("packing")
        upcoming = [(k,x) for k, arr in state["packing"].items() for x in arr if not x["done"]][:4]
        if not upcoming:
            st.success("Всё готово!")
        for category, item in upcoming:
            c, d = st.columns([5,1])
            c.write(item["t"])
            if d.button("✓", key="home_"+item["id"], help="Отметить как собранное"):
                change(lambda s: set_item(s,"packing",category,item["id"],True))
    with b.container(border=True):
        st.subheader("Бронирования")
        st.markdown("**✈ Вылет**")
        st.text(nice_date(state["trip"].get("depart")))
        st.markdown("**🏨 Отель**")
        st.text(state["trip"].get("hotel") or "Не указано")
        st.markdown("**✈ Обратный рейс**")
        st.text(nice_date(state["trip"].get("return")))
    st.subheader("Идеи для маршрута")
    for col, name in zip(st.columns(3), ["Бухта Халонг","Хойан","Фукуок"]):
        p = next(p for p in SEED["places"] if p[0]==name)
        with col.container(border=True):
            st.subheader(p[2]+" "+p[0])
            st.caption(p[3])

elif page == PAGES[1]:
    st.title("Данные поездки")
    st.caption("Время рейса указывайте местное для соответствующего аэропорта. Для сохранения нажмите кнопку внизу.")
    fields = [
        ("Основная информация", [("city","Город / курорт","Например, Нячанг"),("travelers","Путешественники","Имена / количество")]),
        ("Перелёт", [("from","Аэропорт вылета",""),("to","Аэропорт прибытия",""),("depart","Вылет — дата и время","ГГГГ-ММ-ДД ЧЧ:ММ"),("arrive","Прилёт — дата и время","ГГГГ-ММ-ДД ЧЧ:ММ"),("airline","Авиакомпания",""),("flight","Номер рейса",""),("pnr","Код бронирования",""),("baggage","Багаж",""),("return","Обратный вылет — дата и время","ГГГГ-ММ-ДД ЧЧ:ММ"),("returnFlight","Обратный рейс","")]),
        ("Отель", [("hotel","Название отеля",""),("hotelAddress","Адрес",""),("checkin","Заезд","ГГГГ-ММ-ДД"),("checkout","Выезд","ГГГГ-ММ-ДД"),("hotelRef","Номер брони",""),("hotelContact","Контакт отеля",""),("transfer","Трансфер","")])]
    with st.form("trip_form_"+epoch):
        vals={}
        for section, rows in fields:
            st.subheader(section)
            for i in range(0,len(rows),2):
                cols=st.columns(2)
                for col,(key,label,ph) in zip(cols,rows[i:i+2]):
                    value=str(baseline["trip"].get(key,"")).replace("T"," ") if key in ("depart","arrive","return") else str(baseline["trip"].get(key,""))
                    vals[key]=col.text_input(label,value=value,placeholder=ph,max_chars=500)
        submitted=st.form_submit_button("Сохранить данные",type="primary")
    if submitted:
        try:
            for k in ("depart","arrive","return"):
                if vals[k].strip():
                    vals[k]=datetime.fromisoformat(vals[k].strip()).isoformat(timespec="minutes")
            for k in ("checkin","checkout"):
                if vals[k].strip():
                    vals[k]=date.fromisoformat(vals[k].strip()).isoformat()
        except ValueError:
            st.error("Проверьте даты и время. Например: 2027-01-15 18:30.")
        else:
            change(lambda s:update_fields(s, vals, baseline["trip"]))

elif page in (PAGES[2], PAGES[5]):
    kind = "packing" if page==PAGES[2] else "shopping"
    st.title("Что взять с собой" if kind=="packing" else "Что купить во Вьетнаме")
    progress(kind)
    filter_ = st.radio("Показать",["Все","Не выполнено","Готово"],horizontal=True,key=kind+"_filter")
    for category, items in state[kind].items():
        with st.container(border=True):
            st.subheader(category)
            st.caption(f"{sum(x['done'] for x in items)} из {len(items)}")
            for item in items:
                if filter_!="Все" and bool(item["done"]) != (filter_=="Готово"):
                    continue
                a,b,c=st.columns([1,8,1],vertical_alignment="center")
                if a.button("☑" if item["done"] else "☐",key="toggle_"+item["id"],help="Изменить отметку"):
                    change(lambda s:set_item(s,kind,category,item["id"],not item["done"]))
                b.write(("✓ " if item["done"] else "")+item["t"])
                if c.button("×",key="del_"+item["id"],help="Удалить пункт"):
                    change(lambda s:remove_item(s,kind,category,item["id"]),"Пункт удалён")
            with st.form("add_"+kind+category,clear_on_submit=True):
                text=st.text_input("Новый пункт",placeholder="Добавить свой пункт",max_chars=200,label_visibility="collapsed")
                add=st.form_submit_button("+ Добавить")
            if add and text.strip():
                change(lambda s:add_item(s,kind,category,text.strip()),"Добавлено")

elif page == PAGES[3]:
    st.title("Что посмотреть")
    region=st.radio("Регион",["Все","Север","Центр","Юг","Избранное"],horizontal=True)
    arr=[p for p in SEED["places"] if region=="Все" or p[1]==region or (region=="Избранное" and p[0] in state["saved"])]
    if not arr:
        st.info("Пока нет сохранённых мест.")
    for i in range(0,len(arr),3):
        for col,p in zip(st.columns(3),arr[i:i+3]):
            with col.container(border=True):
                st.caption(p[1]); st.subheader(p[2]+" "+p[0]); st.write(p[3])
                selected=p[0] in state["saved"]
                if st.button("✓ Сохранено" if selected else "+ В избранное",key="place_"+p[0],use_container_width=True):
                    change(lambda s:set_favorite(s,p[0],not selected))
                st.link_button("Открыть на карте","https://www.google.com/maps/search/?api=1&query="+quote(p[0]+", Vietnam"),use_container_width=True)
    st.info("Проверьте актуальные часы работы и время дороги перед посещением.")

elif page == PAGES[4]:
    st.title("Маршрут по дням")
    with st.form("add_plan",clear_on_submit=True):
        c1,c2=st.columns(2)
        when=c1.date_input("Дата",value=None)
        favorite=c2.selectbox("Избранное место",["Другое"]+state["saved"])
        title=st.text_input("Событие или место",max_chars=200)
        detail=st.text_area("План, время, транспорт",max_chars=3000)
        add=st.form_submit_button("+ Добавить в маршрут",type="primary")
    if add:
        title=title.strip() or (favorite if favorite!="Другое" else "")
        if title:
            change(lambda s:append_record(s,"plan",{"date":when.isoformat() if when else "", "title":title,"detail":detail}),"Добавлено в маршрут")
        else: st.warning("Укажите название события.")
    for item in sorted(state["plan"],key=lambda x:x["date"] or "9999"):
        with st.container(border=True):
            st.caption(nice_date(item["date"]) if item["date"] else "Без даты")
            st.subheader(item["title"])
            st.text(item["detail"])
            with st.expander("Редактировать"):
                old_item = next((x for x in baseline["plan"] if x["id"]==item["id"]),item)
                with st.form("edit_"+item["id"]+"_"+epoch):
                    try: current=date.fromisoformat(old_item["date"])
                    except ValueError: current=None
                    v=st.date_input("Дата",value=current)
                    t=st.text_input("Название",value=old_item["title"],max_chars=200)
                    d=st.text_area("План",value=old_item["detail"],max_chars=3000)
                    update=st.form_submit_button("Сохранить")
                if update and t.strip():
                    change(lambda s:replace_record(s,"plan",item["id"],{"date":v.isoformat() if v else "","title":t.strip(),"detail":d},old_item))
                if st.button("Удалить событие",key="remove_"+item["id"]):
                    change(lambda s:delete_record(s,"plan",item["id"]),"Событие удалено")
    if not state["plan"]: st.info("Маршрут пока пуст.")

elif page == PAGES[6]:
    st.title("Бюджет путешествия")
    st.caption("Все расходы в выбранной валюте. Автоматического пересчёта нет.")
    used=sum(float(x["amount"]) for x in state["expenses"])
    for col,label,n in zip(st.columns(3),("План","Потрачено","Остаток"),(state["budget"],used,state["budget"]-used)):
        col.metric(label,fmt_money(n))
    with st.form("budget_"+epoch):
        a,b=st.columns(2)
        total=a.number_input("Бюджет",min_value=0.0,max_value=1e12,value=float(baseline["budget"]),step=10.0)
        currencies=["EUR","RUB","USD","VND"]
        currency=b.selectbox("Валюта",currencies,index=currencies.index(baseline["currency"]))
        confirm=st.checkbox("Если меняю валюту, понимаю: суммы не пересчитываются.")
        submit=st.form_submit_button("Сохранить бюджет")
    if submit:
        if currency != baseline["currency"] and state["expenses"] and not confirm:
            st.warning("Подтвердите смену валюты.")
        else:
            def edit_budget(s):
                if total != baseline["budget"]:
                    s["budget"] = total
                if currency != baseline["currency"]:
                    if s["expenses"] and not confirm:
                        raise RuntimeError("Confirmation required")
                    s["currency"] = currency
                return s
            change(edit_budget)
    with st.form("add_expense",clear_on_submit=True):
        st.subheader("Новый расход")
        name=st.text_input("Название",max_chars=200)
        a,b=st.columns(2)
        amount=a.number_input("Сумма",min_value=0.0,max_value=1e12,step=0.01,format="%.2f")
        cat=b.selectbox("Категория",["Еда","Отель","Перелёт","Транспорт","Экскурсии","Покупки","Другое"])
        add=st.form_submit_button("+ Добавить расход",type="primary")
    if add:
        if name.strip() and amount>0:
            change(lambda s:append_record(s,"expenses",{"title":name.strip(),"amount":amount,"cat":cat}),"Расход добавлен")
        else: st.warning("Введите название и положительную сумму.")
    st.subheader("Расходы")
    if not state["expenses"]: st.info("Добавьте первый расход.")
    for x in reversed(state["expenses"]):
        a,b,c=st.columns([5,3,1])
        a.write(x["title"]); a.caption(x["cat"]); b.write(fmt_money(x["amount"]))
        if c.button("×",key="expense_"+x["id"],help="Удалить расход"):
            change(lambda s:delete_record(s,"expenses",x["id"]),"Расход удалён")

elif page == PAGES[7]:
    st.title("Общие заметки")
    with st.form("notes_"+epoch):
        notes=st.text_area("Контакты, полезные фразы, идеи",value=baseline["notes"],height=350,max_chars=20000)
        submit=st.form_submit_button("Сохранить заметки",type="primary")
    if submit:
        def update(s):
            # Notes are a single field: don't overwrite an unseen concurrent edit.
            if s["notes"] != baseline["notes"]:
                raise RuntimeError("Concurrent edit")
            return set_top(s,notes=notes)
        change(update)

else:
    st.title("Общий доступ и резервная копия")
    if shared:
        if app.get("public_url"):
            st.write("Отправьте попутчикам полную ссылку — по ней можно просматривать и редактировать общий план.")
            st.code(str(app["public_url"]).rstrip("/")+"/?"+urlencode({"plan":token}),language=None)
        else:
            st.info("Скопируйте полную ссылку из адресной строки.")
        st.warning("Любой, у кого есть полная ссылка, может редактировать план. Не храните здесь пароли, банковские данные и паспортные сканы.")
    else:
        st.info("После настройки Google Таблицы и секретов здесь появится общая ссылка.")
    st.download_button("Скачать резервную копию",json.dumps(state,ensure_ascii=False,indent=2),"vietnam-trip-backup.json","application/json")
    st.subheader("Восстановить план")
    uploaded=st.file_uploader("JSON-копия предыдущего планировщика",type=["json"])
    confirmed=st.checkbox("Понимаю, что восстановление заменит весь текущий общий план.")
    if st.button("Восстановить из копии",disabled=not (uploaded and confirmed)):
        try:
            imported=import_plan(json.loads(uploaded.getvalue()))
        except Exception:
            st.error("Файл не является подходящей резервной копией.")
        else:
            change(lambda _:imported,"План восстановлен")
