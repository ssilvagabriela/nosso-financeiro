from datetime import date
from copy import deepcopy
from uuid import uuid4
import calendar

def uid():
    return uuid4().hex

def today():
    return date.today().isoformat()

def money(v):
    """Formata um valor para exibição em moeda brasileira."""
    try:
        v = float(v or 0)
    except (TypeError, ValueError):
        v = 0.0
    return 'R$ ' + f'{v:,.2f}'.translate(str.maketrans(',.', '.,'))

def coverage(paid=0, reserved=0, total=0):
    """Calcula percentuais seguros para barras segmentadas de cobertura."""
    try:
        paid = float(paid or 0)
        reserved = float(reserved or 0)
        total = float(total or 0)
    except (TypeError, ValueError):
        paid = reserved = total = 0.0
    if total <= 0:
        return (0.0, 0.0, 0.0)
    paid_pct = max(0.0, min(100.0, paid / total * 100))
    reserved_pct = max(0.0, min(100.0 - paid_pct, reserved / total * 100))
    return (paid_pct, reserved_pct, max(0.0, min(100.0, paid_pct + reserved_pct)))

def monthly_progress(net, goal):
    """Retorna percentual visual de meta mensal, limitado entre zero e cem."""
    try:
        net = float(net or 0)
        goal = float(goal or 0)
    except (TypeError, ValueError):
        net = goal = 0.0
    if goal <= 0:
        return 0.0
    return max(0.0, min(100.0, net / goal * 100))

def blank():
    return dict(accounts=[], goals=[], work=[], annuals=[], settings=dict(incc=0, advance=0, financing=280000, feeRate=0, extra=0, horizon=12))

def last(account):
    """Return latest dated balance, or the undated opening balance."""
    history = account.get('hist') or []
    dated = [entry for entry in history if entry.get('date')]
    if dated:
        return max(dated, key=lambda entry: entry['date'])
    return history[-1] if history else {'date': None, 'v': 0.0}


def balance(account, day, value):
    history = [entry for entry in account.get('hist', []) if entry.get('date') != day]
    history.append({'date': day, 'v': round(value, 2)})
    account['hist'] = sorted(history, key=lambda entry: entry.get('date') or '')


def balance_series(accounts):
    """Only show dates with known balances for every account."""
    histories = [sorted((h for h in a.get('hist', []) if h.get('date')),
                        key=lambda h: h['date']) for a in accounts]
    dates = sorted({h['date'] for history in histories for h in history})
    points = []
    for day in dates:
        known = [next((h['v'] for h in reversed(history) if h['date'] <= day), None)
                 for history in histories]
        if all(value is not None for value in known):
            points.append({'Data': day, 'Patrimônio': round(sum(known), 2)})
    return points


def paid(g):
    return sum((p['v'] for p in g['parts'] if p.get('paid')))

def reserve(g):
    return round(sum((e['v'] for e in g['entries'])) - sum((p.get('used', 0) for p in g['parts'] if p.get('paid'))), 2)

def cost(g):
    return g['budget'] if g.get('contract') is None else g['contract']

def totals(s):
    t = sum((last(a)['v'] for a in s['accounts']))
    r = sum((reserve(g) for g in s['goals'])) + sum((a.get('reserve', 0) for a in s['annuals']))
    return (t, r, t - r)

def monthadd(m, i):
    y, k = map(int, m.split('-'))
    y, k = divmod(y * 12 + k - 1 + i, 12)
    return f'{y:04}-{k + 1:02}'

def gap(a, b):
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])

def real(w, k):
    return w.get(k) is not None and (w.get(k + 'Confirmed') is True if k + 'Confirmed' in w else not w.get('sourceProjection'))

def forecast(s):
    if not s['work']:
        return []
    start = min((w['month'] for w in s['work']))
    cfg = s['settings']
    out = []
    end = max([cfg.get('horizon', 12)] + [gap(start, w['month']) + 1 for w in s['work']] + [gap(start, a['date'][:7]) + 1 for a in s['annuals']])
    for i in range(min(int(end), 240)):
        m = monthadd(start, i)
        w = next((w for w in s['work'] if w['month'] == m), {})
        p = out[-1] if out else {}
        pay = w.get('pay', {})
        hist = sorted([x for x in s['work'] if x['month'] < m], key=lambda x: x['month'])
        obs = [x for x in hist if real(x, 'work') and x['work'] > 0]
        rates = [(b['work'] / a['work']) ** (1 / gap(a['month'], b['month'])) - 1 for a, b in zip(obs, obs[1:]) if gap(a['month'], b['month']) > 0]
        eff = [x.get('pay', {}).get('fee', {}).get('v', x.get('fee', 0)) / x['debt'] for x in hist if real(x, 'debt') and x['debt'] > 0 and (real(x, 'fee') or x.get('pay', {}).get('fee'))]
        base = w.get('base', p.get('base', 0))
        incc = w.get('incc', cfg.get('incc', 0))
        monthly = pay.get('monthly', {}).get('v', w.get('monthly', round(p['monthly'] * (1 + p['incc'] / 100), 2) if p else base))
        work = w['work'] if real(w, 'work') else round(min(100, max(0, p.get('work', 0) * (1 + sum(rates) / len(rates)) if rates else p.get('work', 0) + cfg.get('advance', 0))), 2)
        debt = w['debt'] if real(w, 'debt') else round(p.get('debt', 0) + max(0, work - p.get('work', 0)) * cfg.get('financing', 280000) / 100, 2)
        fee = pay.get('fee', {}).get('v', w['fee'] if w.get('fee') is not None and not w.get('sourceProjection') else round(debt * (sum(eff) / len(eff) if eff else cfg.get('feeRate', 0) / 100) + (0 if eff else cfg.get('extra', 0)), 2))
        out.append(dict(month=m, base=base, incc=incc, monthly=monthly, work=work, debt=debt, fee=fee, pay=pay, raw=w))
    return out

def annual_value(a, fs):
    if a.get('paid'):
        return a.get('paidValue', a.get('override') or a['base'])
    if a.get('override') is not None:
        return a['override']
    v = a['base']
    for f in fs:
        if a['reference'] <= f['month'] < a['date'][:7]:
            v *= 1 + f['incc'] / 100
    return round(v, 2)

def tasks(s):
    fs = forecast(s)
    out = []
    for g in s['goals']:
        if g['status'] == 'Cancelado':
            continue
        for p in g['parts']:
            out.append(dict(kind='goal', id=g['id'], key=p['id'], name=g['name'], cat=g['cat'], date=p['date'], v=p['v'], paid=p.get('paid'), source=p.get('source', ''), estimated=False))
    for f in fs:
        for k, label in [('monthly', 'Parcela mensal'), ('fee', 'Evolução de obra')]:
            if f[k] > 0:
                p = f['pay'].get(k, {})
                out.append(dict(kind='work', id=f['month'], key=k, name=label, cat='Apartamento', date=f['raw'].get('due_date') or f['month'] + '-10', v=f[k], paid=p.get('date'), source=p.get('source', ''), estimated=not (p or real(f['raw'], k))))
    for a in s['annuals']:
        out.append(dict(kind='annual', id=a['id'], key='', name='Parcela anual', cat='Apartamento', date=a['date'], v=annual_value(a, fs), paid=a.get('paid'), source=a.get('source', ''), estimated=not (a.get('paid') or a.get('override') is not None)))
    return sorted(out, key=lambda t: (t['date'] is None, t['date'] or ''))

def category(s, c):
    ts = [t for t in tasks(s) if t['cat'] == c]
    gs = [g for g in s['goals'] if g['cat'] == c and g['status'] != 'Cancelado']
    planned = sum((cost(g) for g in gs if g.get('contract') is None))
    p = sum((t['v'] for t in ts if t['paid']))
    confirmed = sum((t['v'] for t in ts if not t['paid'] and (not t['estimated'])))
    projected = sum((t['v'] for t in ts if not t['paid'] and t['estimated']))
    res = sum((reserve(g) for g in gs)) + (sum((a.get('reserve', 0) for a in s['annuals'])) if c == 'Apartamento' else 0)
    return dict(Previsto=p + confirmed + projected + planned, Pago=p, Reservado=res, Confirmado=confirmed, Projetado=projected, Planejado=planned)

def stats(es, m):
    vs = [e['v'] for e in es if (e.get('date') or '').startswith(m) and e.get('type') not in ('opening', 'payment', 'reversal')]
    return (sum((v for v in vs if v > 0)), -sum((v for v in vs if v < 0)), sum(vs))

def annual_history(a):
    es = a.setdefault('entries', [])
    diff = round(a.get('reserve', 0) - sum((e['v'] for e in es)), 2)
    if diff:
        es.append(dict(date=None, v=diff, type='opening'))
    return es

def locate(s, t):
    if t['kind'] == 'goal':
        g = next((g for g in s['goals'] if g['id'] == t['id']))
        return (g, next((p for p in g['parts'] if p['id'] == t['key'])))
    if t['kind'] == 'annual':
        a = next((a for a in s['annuals'] if a['id'] == t['id']))
        return (a, a)
    w = next((w for w in s['work'] if w['month'] == t['id']), None)
    return (w, (w or {}).get('pay', {}).get(t['key']))

def payment(s, t, d, source, payer, used, aid, already):
    g, p = locate(s, t)
    v = t['v']
    available = reserve(g) if t['kind'] == 'goal' else g.get('reserve', 0) if t['kind'] == 'annual' else 0
    if t['paid']:
        raise ValueError('Já pago.')
    used = v if source == 'reserve' else used if source == 'mixed' else 0
    if not 0 <= used <= min(v, available) or (source == 'mixed' and (not 0 < used < v)):
        raise ValueError('Reserva insuficiente ou valor misto inválido.')
    debit = v if source == 'account' else used
    actual = 0 if already else debit
    a = next((a for a in s['accounts'] if a['id'] == aid), None)
    if actual and (not a or last(a)['v'] < actual or (last(a)['date'] is not None and d < last(a)['date'])):
        raise ValueError('Conta, saldo ou data inválidos.')
    tx = dict(accountId=aid, actualDebit=actual, used=used, date=d, before=deepcopy(a['hist']) if a else None)
    src = source + (' · ' + payer if payer else '')
    if t['kind'] == 'goal':
        p.update(paid=d, used=used, source=src, debit=debit, tx=tx)
        g['status'] = 'Quitado' if all((p.get('paid') for p in g['parts'])) else 'Em pagamento'
    elif t['kind'] == 'annual':
        annual_history(g)
        g.update(paid=d, paidValue=v, source=src, tx=tx, reserve=round(available - used, 2))
        if used:
            g['entries'].append(dict(date=d, v=-used, type='payment'))
    else:
        if g is None:
            g = dict(month=t['id'], pay={})
            s['work'].append(g)
        k = t['key']
        g.setdefault('pay', {})[k] = dict(date=d, v=v, source=src, tx=tx, prior=dict(value=g.get(k), confirmed=g.get(k + 'Confirmed')))
        g[k] = v
        if k == 'fee':
            g['feeConfirmed'] = True
    if actual:
        balance(a, d, last(a)['v'] - actual)

def reverse(s, t, reason):
    g, p = locate(s, t)
    tx = p.get('tx') if p else None
    if not tx or not {'actualDebit', 'used', 'date', 'before', 'accountId'}.issubset(tx) or not reason.strip():
        raise ValueError('Estorno exige metadados e motivo.')
    if tx['actualDebit']:
        a = next((a for a in s['accounts'] if a['id'] == tx['accountId']), None)
        expected = {'hist': deepcopy(tx['before'])}
        balance(expected, tx['date'], last(expected)['v'] - tx['actualDebit'])
        if not a or a['hist'] != expected['hist']:
            raise ValueError('Saldo alterado posteriormente; conciliação necessária.')
        a['hist'] = deepcopy(tx['before'])
    s.setdefault('reversals', []).append(dict(kind=t['kind'], id=t['id'], key=t['key'], date=today(), reason=reason, payment=deepcopy(p)))
    if t['kind'] == 'goal':
        p.update(paid='', used=0, source='', debit=0)
        p.pop('tx')
        p.pop('payer', None)
        p.pop('payment_source', None)
        g['status'] = 'Em pagamento' if paid(g) else 'Contratado'
    elif t['kind'] == 'annual':
        annual_history(g)
        g['reserve'] += tx['used']
        if tx['used']:
            g['entries'].append(dict(date=today(), v=tx['used'], type='reversal'))
        for k in ('paid', 'paidValue', 'source', 'tx'):
            g.pop(k, None)
    else:
        k = t['key']
        prior = p.get('prior', {})
        del g['pay'][k]
        for field, val in [(k, prior.get('value')), (k + 'Confirmed', prior.get('confirmed'))]:
            if val is None:
                g.pop(field, None)
            else:
                g[field] = val
