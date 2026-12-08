import streamlit as st
import pandas as pd
import json, os
from pathlib import Path
from datetime import datetime
from finance import *
st.set_page_config(page_title='Nosso Financeiro', page_icon='💜', layout='wide')
from html import escape
from repository import GoogleSheetsRepository, RepositoryError, tables_to_state, state_to_tables, save_state
import plotly.express as px
import plotly.graph_objects as go
st.markdown('<style>' + (Path(__file__).parent / 'assets/styles.css').read_text(encoding='utf-8') + '</style>', unsafe_allow_html=True)

def brdate(d):
    return str(d)[8:10] + '/' + str(d)[5:7] + '/' + str(d)[:4] if d and len(str(d)) >= 10 else str(d or '—')

def brmonth(d):
    return str(d)[5:7] + '/' + str(d)[:4]

def chart(fig):
    fig.update_layout(template='plotly_white', paper_bgcolor='white', plot_bgcolor='white', font_color='#292039', height=310, margin=dict(l=25, r=25, t=25, b=25), legend=dict(orientation='h', y=1.12), separators=',.')
    st.plotly_chart(fig, use_container_width=True)

def load_google_state(force=False):
    if not force and st.session_state.get('data') is not None:
        return
    st.session_state.loading = True
    try:
        response = GoogleSheetsRepository().get_state()
        revision = response['revision']
        state = tables_to_state(response['tables'])
        st.session_state.original_tables = response['tables']
        st.session_state.committed = deepcopy(state)
        st.session_state.write_blocked = False
        st.session_state.write_error = None
        st.session_state.data = state
        st.session_state.revision = revision
        st.session_state.load_error = None
        st.session_state.last_sync = datetime.now().isoformat(timespec='seconds')
    except Exception as exc:
        if isinstance(exc, RepositoryError):
            message = str(exc)
        else:
            message = 'Não foi possível consultar o Google Sheets.'
        st.session_state.load_error = message
    finally:
        st.session_state.loading = False
if 'data' not in st.session_state:
    st.session_state.data = None
load_google_state()
s = st.session_state.data
if st.session_state.get('load_error'):
    st.warning('Falha ao sincronizar: ' + st.session_state.load_error + ' Os dados anteriormente carregados, quando disponíveis, foram preservados.')
if st.sidebar.button('Atualizar dados do Google Sheets', key='refresh_google'):
    load_google_state(force=True)
    st.rerun()
if st.session_state.get('write_error'):
    st.error(st.session_state.write_error)
if st.session_state.pop('saved_notice', False):
    st.success('Alteração salva no Google Sheets.')
if st.session_state.get('last_sync'):
    st.sidebar.caption('Última sincronização: ' + st.session_state.last_sync.replace('T', ' '))
if s is None:
    st.error('Nenhuma base carregada. Atualize os dados para tentar novamente.')
    st.stop()

READ_ONLY = bool(st.session_state.get('write_blocked') or st.session_state.get('load_error'))

def save():
    if READ_ONLY:
        return
    try:
        tables = state_to_tables(st.session_state.data, st.session_state.original_tables)
        with st.spinner('Salvando no Google Sheets...'):
            save_state(GoogleSheetsRepository(), tables, st.session_state.revision, uid())
        load_google_state(force=True)
        if st.session_state.get('load_error'):
            raise RepositoryError('Gravação enviada, mas sincronização não confirmada.')
        st.session_state.write_error = None
        st.session_state.saved_notice = True
    except Exception as exc:
        st.session_state.data = deepcopy(st.session_state.committed)
        st.session_state.write_blocked = True
        st.session_state.write_error = str(exc) if isinstance(exc, RepositoryError) else 'Falha ao preparar gravação. Atualize os dados.'
    st.rerun()

def metrics(d):
    colors = ['#7a3e9d', '#16a085', '#ffb55c', '#4cc9e8', '#ff6b9d', '#7a3e9d']
    cards = ''.join((f'<div class="kpi" style="border-top:3px solid {colors[i % len(colors)]}"><label>{escape(k)}</label><strong>{escape(money(v))}</strong></div>' for i, (k, v) in enumerate(d.items())))
    st.markdown('<div class="kpi-grid">' + cards + '</div>', unsafe_allow_html=True)

def hero(t, r, f):
    st.markdown(f'<div class="hero"><small>Patrimônio disponível</small><strong>{money(f)}</strong><div class="hero-row"><div><small>Patrimônio total</small><b>{money(t)}</b></div><div><small>Reservado</small><b>{money(r)}</b></div></div></div>', unsafe_allow_html=True)

def summary(c):
    metrics(category(s, c))

def dateinput(label, key, default=None):
    return st.date_input(label, date.fromisoformat(default or today()), key=key).isoformat()

def num(label, key, value=0.0, minimum=0.0, maximum=None, integer=False):
    if integer:
        iv = int(value or 0)
        mn = int(minimum or 0)
        mx = None if maximum is None else int(maximum)
        return st.number_input(label, min_value=mn, value=iv, max_value=mx, step=1, key=key)
    fv = float(value or 0)
    mn = float(minimum or 0)
    mx = None if maximum is None else float(maximum)
    return st.number_input(label, min_value=mn, max_value=mx, value=fv, step=0.01, key=key)

def table(rows):
    if rows:
        df = pd.DataFrame(rows)
        if 'Valor' in df.columns:
            df['Valor'] = df['Valor'].map(lambda v: money(v) if isinstance(v, (int, float)) else v)
        st.dataframe(df, hide_index=True, use_container_width=True)
    else:
        st.caption('Nenhum registro.')

def segmented_progress(paid, reserved, total, label='Cobertura'):
    paid_pct, reserved_pct, total_pct = coverage(paid, reserved, total)
    paid_width = max(0.0, min(paid_pct, 100.0))
    reserved_width = max(0.0, min(reserved_pct, 100.0 - paid_width))
    html = f'<div class="segmented-progress" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{total_pct:.0f}"><div class="paid" style="width:{paid_width:.2f}%"></div><div class="reserved" style="width:{reserved_width:.2f}%"></div></div><div class="progress-caption">{escape(label)}: <strong>{total_pct:.0f}%</strong></div>'
    st.markdown(html, unsafe_allow_html=True)

def history(entries, annual=False):
    es = [] if entries is None else list(entries)
    if not es:
        st.info('Nenhum registro no histórico de reservas.')
        return
    labels = {'reserve': 'Aporte', 'release': 'Liberação', 'payment': 'Utilização em pagamento', 'reversal': 'Estorno', 'opening': 'Saldo inicial'}
    rows = []
    for e in sorted(es, key=lambda x: str(x.get('date') or ''), reverse=True):
        if e.get('date') is None and e.get('type') == 'opening':
            continue
        typ = e.get('type', 'reserve')
        value = float(e.get('v') or 0)
        if typ == 'reserve':
            display = '+' + ' ' + money(value)
        elif typ in ('release', 'payment', 'reversal'):
            display = '- ' + money(abs(value))
        else:
            display = money(value)
        rows.append({'Data': brdate(e.get('date')), 'Operação': labels.get(typ, typ.title()), 'Valor': display})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

def act(fn):
    if READ_ONLY:
        st.info('Modo somente leitura: operação não habilitada nesta etapa.')
        return
    try:
        fn()
        save()
    except (ValueError, KeyError, TypeError) as e:
        st.session_state.data = deepcopy(st.session_state.committed)
        st.session_state.write_error = str(e)
        st.rerun()

def reserve_ui(g, annual=False, key=''):
    k = key + g['id']
    available = g.get('reserve', 0) if annual else reserve(g)
    limit = annual_value(g, forecast(s)) if annual else cost(g) - paid(g)
    with st.popover('Reserva / liberação'):
        op = st.radio('Operação', ['Aporte', 'Liberação'], key=k + 'op')
        d = dateinput('Data', k + 'rd')
        v = num('Valor', k + 'rv')
        if st.button('Confirmar', key=k + 'rs', disabled=READ_ONLY):

            def run():
                if v <= 0 or v > (available if op == 'Liberação' else min(totals(s)[2], limit - available)):
                    raise ValueError('Valor excede o disponível.')
                delta = v if op == 'Aporte' else -v
                es = annual_history(g) if annual else g['entries']
                es.append(dict(date=d, v=delta, type='reserve' if delta > 0 else 'release'))
                if annual:
                    g['reserve'] = round(available + delta, 2)
            act(run)

@st.dialog('Registrar pagamento')
def pay_dialog(t):
    g, p = locate(s, t)
    av = reserve(g) if t['kind'] == 'goal' else g.get('reserve', 0) if t['kind'] == 'annual' else 0
    metrics({t['name']: t['v']})
    st.caption('Reserva disponível: ' + money(av))
    d = dateinput('Pago em', 'pd')
    labels = {'external': 'Conta pessoal externa', 'third': 'Terceiro', 'account': 'Saldo livre de conta cadastrada', 'reserve': 'Valor reservado', 'mixed': 'Reserva + recursos externos'}
    src = st.radio('Origem', list(labels), format_func=labels.get)
    payer = st.text_input('Responsável') if src in ('third', 'mixed', 'external') else ''
    u = num('Valor da reserva', 'pu') if src == 'mixed' else t['v'] if src == 'reserve' else 0
    debit = t['v'] if src == 'account' else u
    already = st.checkbox('Débito já refletido no saldo') if debit else False
    aid = st.selectbox('Conta', [None] + [a['id'] for a in s['accounts']], format_func=lambda x: next((a['name'] for a in s['accounts'] if a['id'] == x), 'Selecione')) if debit and (not already) else None
    metrics({'Patrimônio livre após': totals(s)[2] + u - (0 if already else debit)})
    if st.button('Confirmar pagamento', type='primary', disabled=READ_ONLY):
        act(lambda: payment(s, t, d, src, payer, u, aid, already))

@st.dialog('Editar / estornar pagamento')
def edit_dialog(t):
    g, p = locate(s, t)
    if p and p.get('tx'):
        st.warning('O estorno reabre a obrigação e restaura o saldo somente se não houver alterações posteriores.')
        reason = st.text_input('Motivo')
        if st.button('Estornar', disabled=READ_ONLY):
            act(lambda: reverse(s, t, reason))
    elif t['kind'] == 'goal':
        d = dateinput('Vencimento', 'ed', p['date'])
        v = num('Valor', 'ev', p['v'])
        pd_ = st.text_input('Pago em (AAAA-MM-DD ou vazio)', p.get('paid', ''))
        src = st.text_input('Responsável', p.get('source', ''))
        if st.button('Salvar', disabled=READ_ONLY):

            def run():
                if pd_:
                    date.fromisoformat(pd_)
                if pd_ and (not p.get('paid')):
                    raise ValueError('Use Registrar pagamento.')
                if (p.get('used') or p.get('debit')) and (pd_ != p.get('paid') or v != p['v']):
                    raise ValueError('Conciliação necessária.')
                p.update(date=d, v=v, paid=pd_, source=src if pd_ else '')
                g['contract'] = sum((x['v'] for x in g['parts']))
                g['status'] = 'Quitado' if all((x.get('paid') for x in g['parts'])) else 'Em pagamento' if paid(g) else 'Contratado'
            act(run)
    else:
        st.info('Pagamento histórico sem metadados para estorno automático.')

def tasklist(ts, key):
    if not ts:
        st.caption('Nenhum compromisso nesta seleção.')
        return
    table([{'Item': t['name'], 'Vencimento': brdate(t['date']), 'Valor': money(t['v']), 'Status': 'Pago' if t['paid'] else 'Estimado' if t['estimated'] else 'Vencido' if (t['date'] and t['date'] < today()) else 'Pendente', 'Origem': t.get('source', '')} for t in ts])
    i = st.selectbox('Selecionar compromisso', range(len(ts)), format_func=lambda i: ts[i]['name'] + ' · ' + brdate(ts[i]['date']) + ' · ' + money(ts[i]['v']), key=key + 'select')
    t = ts[i]
    a, b = st.columns(2)
    if a.button('Editar pagamento' if t['paid'] else 'Registrar pagamento', key=key + 'action', type='primary', disabled=READ_ONLY):
        (edit_dialog if t['paid'] else pay_dialog)(t)
    if not t['paid'] and t['kind'] == 'goal' and b.button('Editar parcela', key=key + 'edit', disabled=READ_ONLY):
        edit_dialog(t)

@st.dialog('Objetivo')
def goal_dialog(cat='Outros', g=None):
    name = st.text_input('Nome', g['name'] if g else '')
    cats = list(dict.fromkeys(['Casamento', 'Apartamento', 'Outros', cat]))
    c = st.selectbox('Categoria', cats, index=cats.index(cat))
    sub = st.text_input('Subcategoria', g.get('sub', '') if g else '')
    budget = num('Orçamento', 'gb', g['budget'] if g else 0)
    monthly = num('Meta mensal', 'gm', g.get('monthly', 0) if g else 0)
    supplier = st.text_input('Fornecedor', g.get('supplier', '') if g else '')
    if st.button('Salvar', type='primary', disabled=READ_ONLY):
        if not name.strip() or budget <= 0:
            st.error('Informe nome e orçamento positivo.')
            return
        obj = dict(name=name, cat=c, sub=sub, budget=budget, monthly=monthly, supplier=supplier)
        if g:
            g.update(obj)
        else:
            s['goals'].append(dict(id=uid(), contract=None, status='Planejado', entries=[], parts=[], **obj))
        save()

@st.dialog('Contratação')
def contract_dialog(g):
    v = num('Valor contratado', 'cv', g['budget'])
    q = num('Parcelas', 'cq', 1, 1, 120, integer=True)
    d = dateinput('Primeiro vencimento', 'cd')
    supplier = st.text_input('Fornecedor', g.get('supplier', ''))
    cents = round(v * 100)
    base = cents // q
    rows = []
    for i in range(q):
        m = monthadd(d[:7], i)
        day = min(int(d[8:]), calendar.monthrange(int(m[:4]), int(m[5:]))[1])
        rows.append(dict(Vencimento=date.fromisoformat(m + f'-{day:02}'), Valor=(base + (cents - base * q if i == q - 1 else 0)) / 100))
    df = st.data_editor(pd.DataFrame(rows), key='contractrows', hide_index=True)
    if st.button('Contratar', disabled=READ_ONLY):
        if v <= 0 or round(df.Valor.sum(), 2) != round(v, 2) or min(df.Valor) <= 0:
            st.error('Confira a soma das parcelas.')
            return
        g.update(contract=v, supplier=supplier, status='Contratado', parts=[dict(id=uid(), date=str(r.Vencimento)[:10], v=float(r.Valor), paid='', used=0, source='') for r in df.itertuples()])
        save()

def goals_view(gs, key, cat='Outros'):
    if st.button('Novo objetivo', key=key + 'new', type='primary', disabled=READ_ONLY):
        goal_dialog(cat)
    a, b, c, d = st.columns(4)
    query = a.text_input('Buscar', key=key + 'q')
    cats = b.selectbox('Categoria', ['Todos'] + sorted(set((g['cat'] for g in gs))), key=key + 'cat')
    sub = c.selectbox('Subcategoria', ['Todos'] + sorted(set((g.get('sub') or 'Sem subcategoria' for g in gs))), key=key + 'sub')
    status = d.selectbox('Status', ['Todos', 'Planejado', 'Em cotação', 'Contratado', 'Em pagamento', 'Quitado', 'Cancelado'], key=key + 'status')
    view = st.segmented_control('Visualização', ['Lista', 'Cartões'], default='Lista', key=key + 'view')
    order = st.selectbox('Ordenar', ['Nome', 'Maior pendente', 'Maior reserva', 'Próximo vencimento'], key=key + 'sort')
    gs = [g for g in gs if query.lower() in (g['name'] + ' ' + g.get('supplier', '')).lower() and (cats == 'Todos' or g['cat'] == cats) and (sub == 'Todos' or (g.get('sub') or 'Sem subcategoria') == sub) and (status == 'Todos' or g['status'] == status)]
    gs.sort(key=lambda g: g['name'] if order == 'Nome' else -cost(g) + paid(g) if order == 'Maior pendente' else -reserve(g) if order == 'Maior reserva' else min([p['date'] for p in g['parts'] if not p.get('paid') and p.get('date')] + ['9999']))
    if not gs:
        st.info('Nenhum objetivo encontrado.')
        return
    if view == 'Lista':
        table([dict(Objetivo=g['name'], Status=g['status'], Previsto=money(cost(g)), Pago=money(paid(g)), Reservado=money(reserve(g))) for g in gs])
    else:
        for g in gs:
            with st.container(border=True):
                st.markdown('**' + g['name'] + '**')
                st.caption(g['cat'] + ' · ' + g['status'])
                metrics({'Previsto': cost(g), 'Pago': paid(g), 'Reservado': reserve(g)})
                segmented_progress(paid(g), reserve(g), cost(g), 'Cobertura')
    selected = st.selectbox('Objetivo para detalhar', gs, format_func=lambda g: g['name'], key=key + 'selected')
    if st.toggle('Mostrar detalhes', key=key + 'detail'):
        goal_details(selected, key)

def goal_details(g, key):
    k = key + g['id']
    st.subheader(g['name'])
    st.caption(g['cat'] + ' · ' + g['status'])
    metrics({'Estimado': g['budget'], 'Contratado': g.get('contract') or 0, 'Pago': paid(g), 'Reservado': reserve(g), 'Falta reservar': max(0, cost(g) - paid(g) - reserve(g))})
    segmented_progress(paid(g), reserve(g), cost(g), 'Cobertura')
    st.caption('Meta mensal: ' + money(g.get('monthly', 0)))
    if g['status'] != 'Cancelado':
        reserve_ui(g, key=k)
    if st.button('Editar objetivo', key=k + 'edit', disabled=READ_ONLY):
        goal_dialog(g['cat'], g)
    if g.get('contract') is None and g['status'] != 'Cancelado':
        if st.button('Contratar', key=k + 'contract', disabled=READ_ONLY):
            contract_dialog(g)
        if st.button('Alternar cotação', key=k + 'quote', disabled=READ_ONLY):
            g['status'] = 'Planejado' if g['status'] == 'Em cotação' else 'Em cotação'
            save()
        if st.button('Cancelar e liberar reserva', key=k + 'cancel', disabled=READ_ONLY):
            g['entries'].append(dict(date=today(), v=-reserve(g), type='release'))
            g['status'] = 'Cancelado'
            save()
    tasklist([t for t in tasks(s) if t['kind'] == 'goal' and t['id'] == g['id']], k + 'tasks')
    st.markdown('<div class="section-heading">Histórico de reservas</div>', unsafe_allow_html=True)
    with st.expander('Histórico de reservas', expanded=False):
        history(g['entries'])
    st.caption('Saldo reservado atual: ' + money(reserve(g)))

@st.dialog('Conta')
def account_dialog(a=None):
    name = st.text_input('Nome', a['name'] if a else '')
    bank = st.text_input('Instituição', a.get('bank', '') if a else '')
    d = dateinput('Data', 'ad')
    v = num('Saldo', 'av', last(a)['v'] if a else 0)
    if st.button('Salvar', disabled=READ_ONLY):
        if not name.strip():
            st.error('Informe o nome.')
            return
        if a:
            a.update(name=name, bank=bank)
            balance(a, d, v)
        else:
            s['accounts'].append(dict(id=uid(), name=name, bank=bank, hist=[dict(date=d, v=v)]))
        save()

@st.dialog('Dados da construção')
def work_dialog(m):
    w = next((w for w in s['work'] if w['month'] == m), {})
    f = next((f for f in forecast(s) if f['month'] == m), {})
    m = st.text_input('Mês (AAAA-MM)', m, disabled=bool(w))
    fields = {}
    for k, l in [('incc', 'INCC divulgado (%)'), ('base', 'Parcela base'), ('monthly', 'Parcela corrigida'), ('work', 'Obra (%)'), ('debt', 'Saldo devedor Caixa'), ('fee', 'Evolução de obra')]:
        fields[k] = st.text_input(l, str(w[k]) if real(w, k) else '', placeholder=str(f.get(k, '')))
    if st.button('Salvar mês', disabled=READ_ONLY):

        def run():
            date.fromisoformat(m + '-01')
            obj = {**w, 'month': m, 'pay': w.get('pay', {})}
            for k, v in fields.items():
                if not v.strip():
                    obj.pop(k, None)
                    obj[k + 'Confirmed'] = False
                    continue
                x = float(v.replace(',', '.'))
                if not (-100 < x if k == 'incc' else 0 <= x <= 100 if k == 'work' else x >= 0):
                    raise ValueError('Valor inválido: ' + k)
                obj[k] = x
                obj[k + 'Confirmed'] = True
            s['work'] = [x for x in s['work'] if x['month'] != m] + [obj]
        act(run)

@st.dialog('Parcela anual')
def annual_dialog():
    v = num('Valor de referência', 'ab')
    ref = st.text_input('Mês de referência', today()[:7])
    d = dateinput('Vencimento', 'an')
    override = st.text_input('Valor corrigido manual (opcional)')
    if st.button('Cadastrar', disabled=READ_ONLY):

        def run():
            date.fromisoformat(ref + '-01')
            o = float(override.replace(',', '.')) if override else None
            if v <= 0 or ref > d[:7] or (o is not None and o < 0):
                raise ValueError('Confira os valores e datas.')
            s['annuals'].append(dict(id=uid(), base=v, reference=ref, date=d, override=o, reserve=0, entries=[]))
        act(run)

def month_control(key):
    return st.date_input('Mês de referência', date.today(), key=key).isoformat()[:7]

def reserve_month(m, cat='Todos', key=''):
    gs = [g for g in s['goals'] if cat == 'Todos' or g['cat'] == cat]
    es = [e for g in gs for e in g['entries']] + ([e for a in s['annuals'] for e in a.get('entries', [])] if cat in ('Todos', 'Apartamento') else [])
    a, b, c = stats(es, m)
    metrics({'Aportes brutos': a, 'Liberações': b, 'Reserva líquida': c})
    status = st.selectbox('Meta', ['Todos', 'Pendente', 'Atingida'], key=key + 'metastatus')
    for g in gs:
        if g['status'] in ('Quitado', 'Cancelado') or not g.get('monthly'):
            continue
        net = stats(g['entries'], m)[2]
        missing = max(0, min(g['monthly'] - net, cost(g) - paid(g) - reserve(g)))
        if status == 'Pendente' and (not missing) or (status == 'Atingida' and missing):
            continue
        with st.container(border=True):
            pct = monthly_progress(net, g['monthly'])
            status_text = 'Meta atingida' if pct >= 100 else 'Reserva pendente' if net <= 0 else 'Meta parcial'
            st.markdown(f"""<div class="monthly-card {('met' if pct >= 100 else '')}"><div class="monthly-name">{escape(g['name'])}</div><div class="monthly-cat">{escape(g.get('cat', 'Outros'))}</div><div class="monthly-grid"><div><span>Meta mensal</span><strong>{escape(money(g['monthly']))}</strong></div><div><span>Aportes brutos</span><strong>{escape(money(stats(g['entries'], m)[0]))}</strong></div><div><span>Liberações</span><strong>{escape(money(stats(g['entries'], m)[1]))}</strong></div><div><span>Reserva líquida</span><strong>{escape(money(net))}</strong></div><div><span>Falta reservar</span><strong>{escape(money(missing))}</strong></div></div><div class="monthly-bar"><div style="width:{pct:.2f}%"></div></div><div class="monthly-status">{escape(status_text)} · {pct:.0f}%</div></div>""", unsafe_allow_html=True)
            reserve_ui(g, key=key + 'monthly')

def financial_calendar(month, ts, key):
    y = int(month[:4])
    mo = int(month[5:7])
    today_iso = today()
    first = date(y, mo, 1)
    names = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
    week = calendar.monthcalendar(y, mo)
    st.markdown('<div class="calendar-head">' + ''.join((f'<div>{n}</div>' for n in names)) + '</div>', unsafe_allow_html=True)
    for wi, row in enumerate(week):
        cols = st.columns(7)
        for ci, day in enumerate(row):
            with cols[ci]:
                if not day:
                    st.markdown('<div class="calendar-empty"></div>', unsafe_allow_html=True)
                    continue
                iso = f'{y:04}-{mo:02}-{day:02}'
                events = [t for t in ts if t['date'] == iso]
                current = ' today' if iso == today_iso else ''
                html = f'<div class="calendar-cell{current}"><div class="calendar-day">{day:02}</div>'
                for t in events[:4]:
                    cat_color = {'Casamento': '#FF6B9D', 'Apartamento': '#4CC9E8', 'Reservas': '#FFB55C', 'Outros': '#7A3E9D'}.get(t['cat'], '#7A3E9D')
                    status = 'Pago' if t['paid'] else 'Projetado' if t['estimated'] else 'Vencido' if iso < today_iso else 'Pendente'
                    status_color = '#16A085' if status == 'Pago' else '#7A3E9D' if status == 'Projetado' else '#E57373' if status == 'Vencido' else '#B7791F'
                    html += f"""<div class="calendar-event" style="border-left-color:{cat_color}"><span>{escape(t['name'])}</span><strong>{escape(money(t['v']))}</strong><small style="color:{status_color}">{escape(status)}</small></div>"""
                if len(events) > 4:
                    html += f'<small>+{len(events) - 4} compromisso(s)</small>'
                html += '</div>'
                st.markdown(html, unsafe_allow_html=True)
                if events:
                    with st.popover(f'Detalhes · {day:02}/{mo:02}'):
                        for t in events:
                            status = 'Pago' if t['paid'] else 'Projetado' if t['estimated'] else 'Vencido' if iso < today_iso else 'Pendente'
                            st.markdown(f"<strong>{escape(t['name'])}</strong><br>{escape(money(t['v']))}<br><small>{escape(status)}</small>", unsafe_allow_html=True)

def schedule(cat, key):
    ts = [t for t in tasks(s) if t['cat'] == cat]
    a, b, c, d = st.columns(4)
    name = a.selectbox('Item', ['Todos'] + sorted(set((t['name'] for t in ts))), key=key + 'n')
    period = b.selectbox('Mês', ['Todos'] + sorted(set(((t['date'] or '')[:7] for t in ts))), key=key + 'm')
    status = c.selectbox('Status', ['Todos', 'Pago', 'Pendente', 'Vencido'], key=key + 's')
    payer = d.selectbox('Responsável', ['Todos'] + sorted(set((t['source'] for t in ts if t['source']))), key=key + 'p')
    tasklist([t for t in ts if (name == 'Todos' or t['name'] == name) and (period == 'Todos' or (t['date'] or '').startswith(period)) and (payer == 'Todos' or t['source'] == payer) and (status == 'Todos' or (status == 'Pago' and t['paid']) or (status == 'Pendente' and (not t['paid'])) or (status == 'Vencido' and (not t['paid']) and ((t['date'] and t['date'] < today()))))], key + 'rows')

def settings_ui():
    cfg = s['settings']
    fields = {}
    with st.form('settings'):
        fields['incc'] = num('INCC estimado (%)', 'cfgincc', cfg.get('incc', 0), -99.99)
        fields['advance'] = num('Avanço mensal (p.p.)', 'cfgadvance', cfg.get('advance', 0), 0, 100)
        fields['financing'] = num('Valor de referência do financiamento', 'cfgfinancing', cfg.get('financing', 280000), 0)
        fields['feeRate'] = num('Taxa de evolução (%)', 'cfgfeeRate', cfg.get('feeRate', 0), 0)
        fields['extra'] = num('Encargos', 'cfgextra', cfg.get('extra', 0), 0)
        fields['horizon'] = num('Horizonte em meses', 'cfghorizon', cfg.get('horizon', 12), 1, 120, integer=True)
        if st.form_submit_button('Salvar', disabled=READ_ONLY):
            if not 1 <= fields['horizon'] <= 120 or fields['advance'] > 100:
                st.error('Premissas inválidas.')
            else:
                s['settings'].update(fields)
                save()
    st.caption('Projeções não são cobranças oficiais.')
with st.sidebar:
    st.title('Nosso Financeiro')
    if 'page' not in st.session_state:
        st.session_state.page = 'Início'
    for group, links in [('FINANCEIRO', [('Início', '⌂'), ('Contas', '▤'), ('Objetivos', '◎'), ('Planejamento', '▦')]), ('MEUS PROJETOS', [('Casamento', '♡'), ('Apartamento', '⌂')]), ('PREFERÊNCIAS', [('Configurações', '⚙'), ('Backup', '⇩')])]:
        st.caption(group)
        for label, icon in links:
            if st.button(icon + '  ' + label, key='nav' + label, type='primary' if st.session_state.page == label else 'secondary', use_container_width=True):
                st.session_state.page = label
                st.rerun()
    st.caption('Nosso Financeiro · Streamlit 2.0')
page = st.session_state.page
st.title(page)
t, r, f = totals(s)
if page in ('Início', 'Contas'):
    hero(t, r, f)
if page == 'Início':
    m = month_control('home')
    ts = tasks(s)
    pending = [x for x in ts if not x['paid'] and (x['date'] or '').startswith(m)]
    metrics({'Pagamentos pendentes': sum((x['v'] for x in pending)), 'Confirmados': sum((x['v'] for x in pending if not x['estimated'])), 'Projetados': sum((x['v'] for x in pending if x['estimated']))})
    st.subheader('Pendências do mês')
    tasklist(pending, 'home')
    st.subheader('Reservas do mês')
    reserve_month(m, key='home')
    st.subheader('Vencidos anteriores')
    tasklist([x for x in ts if not x['paid'] and (not x['estimated']) and ((x['date'] and x['date'] < today())) and ((x['date'] or '')[:7] < m)], 'late')
    st.subheader('Resumo por categoria')
    table([{'Categoria': c, **{k: money(v) for k, v in category(s, c).items()}} for c in sorted(set(['Casamento', 'Apartamento', 'Outros'] + [g['cat'] for g in s['goals']]))])
elif page == 'Contas':
    if st.button('Nova conta', type='primary', disabled=READ_ONLY):
        account_dialog()
    cols = st.columns(2)
    for i, a in enumerate(s['accounts']):
        with cols[i % 2], st.container(border=True):
            st.subheader(a['name'])
            st.caption(a.get('bank', ''))
            metrics({'Saldo atual': last(a)['v']})
            st.caption('Atualizado em ' + brdate(last(a)['date']))
            if st.button('Atualizar / editar', key=a['id'], disabled=READ_ONLY):
                account_dialog(a)
            with st.expander('Histórico'):
                table([{'Data': brdate(h.get('date')) if h.get('date') else 'Data não informada', 'Saldo': money(h['v'])} for h in sorted(a['hist'], key=lambda h: h.get('date') or '', reverse=True)])
    st.subheader('Evolução patrimonial')
    points = balance_series(s['accounts'])
    if len(points) >= 2:
        df = pd.DataFrame(points)
        df['Data'] = pd.to_datetime(df['Data'])
        fig = px.line(df, x='Data', y='Patrimônio', markers=True,
                      color_discrete_sequence=['#7a3e9d'])
        fig.update_xaxes(tickformat='%d/%m/%Y')
        fig.update_yaxes(tickprefix='R$ ')
        chart(fig)
    else:
        st.info('São necessários pelo menos dois registros datados com saldos conhecidos de todas as contas.')
    if s['accounts']:
        st.subheader('Distribuição por conta')
        chart(px.bar(pd.DataFrame([{'Conta': a['name'], 'Saldo': last(a)['v']}
                                  for a in s['accounts']]), x='Saldo', y='Conta',
                     orientation='h', color_discrete_sequence=['#4cc9e8']))
elif page == 'Objetivos':
    goals_view(s['goals'], 'goals')
elif page == 'Casamento':
    summary('Casamento')
    sub = st.segmented_control('Visualização', ['Fornecedores', 'Cronograma', 'Reservas'], default='Fornecedores')
    gs = [g for g in s['goals'] if g['cat'] == 'Casamento']
    if sub == 'Fornecedores':
        goals_view(gs, 'wed', 'Casamento')
    elif sub == 'Cronograma':
        schedule('Casamento', 'wed')
    else:
        reserve_month(month_control('wm'), 'Casamento', 'wed')
elif page == 'Apartamento':
    summary('Apartamento')
    sub = st.segmented_control('Visualização', ['Resumo', 'Construção', 'Anuais', 'Preparação', 'Projeções'], default='Resumo')
    fs = forecast(s)
    if sub == 'Resumo':
        actual = [x for x in fs if real(x['raw'], 'work')]
        st.metric('Andamento confirmado', f"{(actual[-1]['work'] if actual else 0):.2f}%")
        tasklist([t for t in tasks(s) if t['cat'] == 'Apartamento' and (not t['paid']) and (t['date'] or '').startswith(today()[:7])], 'apt')
    elif sub == 'Construção':
        if st.button('Registrar mês', disabled=READ_ONLY):
            work_dialog(today()[:7])
        a, b, c, d = st.columns(4)
        year = a.selectbox('Ano', ['Todos'] + sorted(set((x['month'][:4] for x in fs))))
        typ = b.selectbox('Origem', ['Todos', 'Confirmados', 'Estimados'])
        ms = c.selectbox('Mensal', ['Todos', 'Pago', 'Pendente'])
        fees = d.selectbox('Evolução', ['Todos', 'Pago', 'Pendente'])
        visible = []
        for x in fs:
            confirmed = real(x['raw'], 'work')
            if year != 'Todos' and (not x['month'].startswith(year)) or (typ == 'Confirmados' and (not confirmed)) or (typ == 'Estimados' and confirmed) or (ms != 'Todos' and bool(x['pay'].get('monthly')) != (ms == 'Pago')) or (fees != 'Todos' and bool(x['pay'].get('fee')) != (fees == 'Pago')):
                continue
            visible.append(x)
        table([{'Mês': brmonth(x['month']), 'INCC': f"{x['incc']:.2f}%".replace('.', ','), 'Obra': f"{x['work']:.2f}%".replace('.', ',') + (' · real' if real(x['raw'], 'work') else ' · estimado'), 'Mensal': money(x['monthly']), 'Evolução': money(x['fee']) + (' · real' if real(x['raw'], 'fee') else ' · estimado'), 'Anual': money(sum((annual_value(a, fs) for a in s['annuals'] if a['date'].startswith(x['month'])))), 'Total': money(x['monthly'] + x['fee'] + sum((annual_value(a, fs) for a in s['annuals'] if a['date'].startswith(x['month']))))} for x in visible])
        if visible:
            m = st.selectbox('Mês para editar ou pagar', [x['month'] for x in visible], format_func=brmonth)
            if st.button('Editar mês', type='primary', disabled=READ_ONLY):
                work_dialog(m)
            tasklist([t for t in tasks(s) if t['kind'] in ('work', 'annual') and (t['date'] or '').startswith(m)], 'work' + m)
    elif sub == 'Anuais':
        if st.button('Nova parcela anual', disabled=READ_ONLY):
            annual_dialog()
        status = st.selectbox('Status', ['Todos', 'Pago', 'Pendente'])
        year = st.selectbox('Ano', ['Todos'] + sorted(set((a['date'][:4] for a in s['annuals']))))
        for a in s['annuals']:
            if year != 'Todos' and (not a['date'].startswith(year)) or (status != 'Todos' and bool(a.get('paid')) != (status == 'Pago')):
                continue
            with st.container(border=True):
                st.subheader(brdate(a['date']))
                metrics({'Valor corrigido': annual_value(a, fs), 'Reservado': a.get('reserve', 0)})
                segmented_progress(0, a.get('reserve', 0), annual_value(a, fs), 'Cobertura reservada')
                reserve_ui(a, True, 'annual')
                tasklist([t for t in tasks(s) if t['kind'] == 'annual' and t['id'] == a['id']], a['id'])
                st.markdown('<div class="section-heading">Histórico de reservas</div>', unsafe_allow_html=True)
                with st.expander('Histórico de reservas', expanded=False):
                    history(a.get('entries', []))
                st.caption('Saldo reservado atual: ' + money(a.get('reserve', 0)))
    elif sub == 'Preparação':
        goals_view([g for g in s['goals'] if g['cat'] == 'Apartamento'], 'apt', 'Apartamento')
    else:
        if fs:
            chart(px.line(pd.DataFrame(fs), x='month', y='work', markers=True, color_discrete_sequence=['#4cc9e8']))
            chart(px.bar(pd.DataFrame(fs), x='month', y=['monthly', 'fee'], color_discrete_sequence=['#7a3e9d', '#ffb55c']))
            table([{'Mês': x['month'], 'Obra': x['work'], 'Saldo devedor': money(x['debt']), 'Evolução': money(x['fee'])} for x in fs])
        settings_ui()
elif page == 'Planejamento':
    m = month_control('plan')
    cat = st.selectbox('Categoria', ['Todos', 'Casamento', 'Apartamento', 'Outros'])
    ts = [t for t in tasks(s) if cat == 'Todos' or t['cat'] == cat]
    view = st.segmented_control('Visualização', ['Tabela', 'Calendário', 'Projeção'], default='Tabela')
    reserve_month(m, cat, 'plan')
    if view == 'Projeção':
        if any(not t['paid'] and t['date'] for t in ts):
            st.bar_chart(pd.DataFrame([{'Mês': (t['date'] or '')[:7], 'Categoria': t['cat'], 'Valor': t['v']} for t in ts if not t['paid'] and t['date']]).pivot_table(index='Mês', columns='Categoria', values='Valor', aggfunc='sum', fill_value=0), color=['#4cc9e8', '#ff6b9d', '#ffb55c'][:len(set((t['cat'] for t in ts if not t['paid'])))])
    elif view == 'Calendário':
        financial_calendar(m, ts, 'plan-calendar')
    else:
        tasklist([t for t in ts if (t['date'] or '').startswith(m)], 'plan')
elif page == 'Configurações':
    settings_ui()
else:
    st.download_button('Exportar backup', json.dumps(s, ensure_ascii=False, indent=2), 'meu-patrimonio-backup.json', 'application/json')
    up = st.file_uploader('Importar backup', type=['json'])
    confirm = st.checkbox('Confirmo substituir os dados atuais')
    if up and confirm and st.button('Importar', disabled=True):
        try:
            obj = json.load(up)
            assert all((isinstance(obj[k], list) for k in ('accounts', 'goals', 'work', 'annuals'))) and isinstance(obj['settings'], dict)
            st.session_state.data = obj
            save()
        except Exception as e:
            st.error('Backup inválido: ' + str(e))
    if st.checkbox('Confirmo apagar todos os dados') and st.button('Reiniciar', disabled=True):
        st.session_state.data = blank()
        save()
    st.caption('Importação e reinicialização permanecem bloqueadas para proteger a base compartilhada.')
