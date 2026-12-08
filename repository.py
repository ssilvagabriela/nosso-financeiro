import calendar
from copy import deepcopy
from uuid import uuid4
import json
from datetime import datetime
from pathlib import Path

import requests

from finance import blank, today


class RepositoryError(RuntimeError):
    pass


class GoogleSheetsRepository:
    def __init__(self, url=None, token=None, verify_ssl=True, timeout=60):
        if url is None or token is None:
            import tomllib
            config_path = Path(__file__).parent / '.streamlit' / 'secrets.toml'
            with config_path.open('rb') as file:
                config = tomllib.load(file).get('google_api', {})
            url = url or config.get('url')
            token = token or config.get('token')
            verify_ssl = config.get('verify_ssl', verify_ssl)
        if not url or not token:
            raise RepositoryError('Configuração da API Google incompleta.')
        self.url = url
        self.token = token
        self.verify_ssl = bool(verify_ssl)
        self.timeout = timeout

    def get_state(self):
        try:
            response = requests.post(
                self.url,
                json={'action': 'get_state', 'token': self.token},
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
            response.raise_for_status()
        except requests.exceptions.Timeout as exc:
            raise RepositoryError('Tempo limite ao consultar o Google Sheets.') from exc
        except requests.exceptions.SSLError as exc:
            raise RepositoryError('Falha de certificado SSL ao consultar o Google Sheets.') from exc
        except requests.exceptions.RequestException as exc:
            raise RepositoryError('Google Sheets indisponível; verifique a conexão.') from exc

        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise RepositoryError('A API Google retornou uma resposta inválida.') from exc
        if not isinstance(data, dict):
            raise RepositoryError('A resposta da API Google possui formato inválido.')
        if not data.get('ok'):
            message = data.get('message') or data.get('error') or 'Erro retornado pela API.'
            raise RepositoryError(str(message))
        if not isinstance(data.get('tables'), dict):
            raise RepositoryError('A resposta da API não contém tabelas válidas.')
        revision = data.get('revision')
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise RepositoryError('A resposta da API não contém uma revisão válida.')
        return data


def _number(value, default=0.0):
    if value is None or value == '':
        return float(default)
    if isinstance(value, bool):
        return float(default)
    try:
        return float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return float(default)


def _text(value, default=''):
    return default if value is None else str(value)


def _payment_label(payment):
    return (_text(payment.get('source')) + (' · ' + _text(payment.get('payer')) if payment.get('payer') else '')) if 'actualDebit' in str(payment.get('transaction_metadata')) else (_text(payment.get('payer')) or _text(payment.get('source')))


def _bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in ('true', '1', 'yes', 'sim', 'active', 'ativo')


def _date(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y-%m-%dT%H:%M:%S'):
        try:
            return datetime.strptime(text[:10] if 'T' not in text else text[:19], fmt).date().isoformat()
        except (TypeError, ValueError):
            pass
    return text[:10] if len(text) >= 10 else text


def _rows(tables, name):
    rows = tables.get(name, [])
    return rows if isinstance(rows, list) else []


def tables_to_state(tables, revision=None):
    state = blank()

    balances_by_account = {}
    for row in _rows(tables, 'account_balances'):
        if not isinstance(row, dict):
            continue
        aid = row.get('account_id')
        balances_by_account.setdefault(str(aid), []).append({
            'date': _date(row.get('date')),
            'v': _number(row.get('balance'), 0),
        })

    for row in _rows(tables, 'accounts'):
        if not isinstance(row, dict):
            continue
        aid = str(row.get('id', ''))
        raw_hist = balances_by_account.get(aid, [])
        dated = sorted([h for h in raw_hist if h['date']], key=lambda h: h['date'])
        undated = [h for h in raw_hist if not h['date']]
        hist = undated + dated
        state['accounts'].append({
            'id': row.get('id'),
            'name': _text(row.get('name')),
            'bank': _text(row.get('bank')),
            'hist': hist,
        })

    payments = [row for row in _rows(tables, 'payments') if isinstance(row, dict) and str(row.get('status', '')).lower() == 'active']

    parts_by_goal = {}
    reservations_by_goal = {}
    for row in _rows(tables, 'goal_installments'):
        if isinstance(row, dict):
            parts_by_goal.setdefault(str(row.get('goal_id')), []).append(row)
    for row in _rows(tables, 'goal_reservations'):
        if isinstance(row, dict):
            reservations_by_goal.setdefault(str(row.get('goal_id')), []).append(row)

    for row in _rows(tables, 'goals'):
        if not isinstance(row, dict):
            continue
        gid = str(row.get('id', ''))
        parts = []
        for part in sorted(parts_by_goal.get(gid, []), key=lambda p: str(p.get('due_date') or '')):
            pid = part.get('id')
            paid_payment = next((p for p in payments if p.get('reference_type') == 'goal' and str(p.get('reference_id')) == str(pid)), None)
            paid_date = _date(paid_payment.get('payment_date')) if paid_payment else ''
            item = {
                'id': pid,
                'date': _date(part.get('due_date')),
                'v': _number(part.get('amount'), 0),
                'paid': paid_date or '',
                'used': _number(paid_payment.get('reserve_used'), 0) if paid_payment else _number(part.get('used'), 0),
                'source': _payment_label(paid_payment) if paid_payment else '',
                'payer': _text(paid_payment.get('payer')) if paid_payment else '',
                'payment_source': _text(paid_payment.get('source')) if paid_payment else '',
            }
            if paid_payment:
                item['debit'] = _number(paid_payment.get('actual_debit'), 0)
                metadata = paid_payment.get('transaction_metadata')
                if isinstance(metadata, str):
                    try:
                        metadata = json.loads(metadata)
                    except (TypeError, ValueError):
                        metadata = None
                if isinstance(metadata, dict):
                    item['tx'] = metadata.get('tx', metadata)
            parts.append(item)

        entries = []
        for entry in sorted(reservations_by_goal.get(gid, []), key=lambda e: str(e.get('date') or '')):
            amount = _number(entry.get('amount'), 0)
            typ = str(entry.get('type') or '').lower()
            if typ in ('release', 'liberacao', 'liberação', 'payment', 'utilizacao', 'utilização'):
                amount = -abs(amount)
            else:
                amount = amount if typ == 'opening' else abs(amount)
            entries.append({'date': _date(entry.get('date')), 'v': round(amount, 2), 'type': typ or 'reserve'})

        contracted = row.get('contracted_value')
        contract = None if contracted in (None, '') else _number(contracted, 0)
        status = _text(row.get('status'), 'Planejado')
        if contract is not None and contract > 0 and parts and all(p.get('paid') for p in parts):
            status = 'Quitado'
        elif parts and any(p.get('paid') for p in parts):
            status = 'Em pagamento'
        state['goals'].append({
            'id': row.get('id'),
            'name': _text(row.get('name')),
            'cat': _text(row.get('category'), 'Outros'),
            'sub': _text(row.get('subcategory')),
            'budget': _number(row.get('budget'), 0),
            'contract': contract,
            'monthly': _number(row.get('monthly_target'), 0),
            'supplier': _text(row.get('supplier')),
            'status': status,
            'entries': entries,
            'parts': parts,
        })

    pay_by_work = {}
    for payment in payments:
        rt = str(payment.get('reference_type') or '').lower()
        if rt in ('monthly', 'fee'):
            pay_by_work.setdefault(str(payment.get('reference_id')), {})[rt] = {
                'date': _date(payment.get('payment_date')),
                'v': _number(payment.get('amount'), 0),
                'source': _payment_label(payment),
                'payer': _text(payment.get('payer')),
                'payment_source': _text(payment.get('source')),
                **_transaction(payment),
            }

    for row in _rows(tables, 'construction'):
        if not isinstance(row, dict):
            continue
        month = str(row.get('month') or '')[:7]
        work_confirmed = _bool(row.get('work_confirmed'))
        debt_confirmed = _bool(row.get('debt_confirmed'))
        fee_confirmed = _bool(row.get('fee_confirmed'))
        item = {
            'month': month,
            'due_date': _date(row.get('due_date')),
            'incc': _number(row.get('incc'), 0),
            'base': _number(row.get('base'), 0),
            'monthly': _number(row.get('monthly'), 0),
            'work': _number(row.get('work'), 0),
            'debt': _number(row.get('debt'), 0),
            'fee': _number(row.get('fee'), 0),
            'workConfirmed': work_confirmed,
            'debtConfirmed': debt_confirmed,
            'feeConfirmed': fee_confirmed,
            'pay': pay_by_work.get(str(row.get('id')), {}),
            'sourceProjection': not (work_confirmed or debt_confirmed or fee_confirmed),
        }
        for field in ('incc', 'base', 'monthly', 'work', 'debt', 'fee'):
            if row.get(field) in (None, ''):
                item.pop(field, None)
        state['work'].append(item)

    annual_reservations = {}
    annual_payments = {}
    for row in _rows(tables, 'annual_reservations'):
        if isinstance(row, dict):
            annual_reservations.setdefault(str(row.get('annual_id')), []).append(row)
    for payment in payments:
        if str(payment.get('reference_type') or '').lower() == 'annual':
            annual_payments[str(payment.get('reference_id'))] = payment

    for row in _rows(tables, 'annual_installments'):
        if not isinstance(row, dict):
            continue
        aid = str(row.get('id', ''))
        entries = []
        for entry in sorted(annual_reservations.get(aid, []), key=lambda e: str(e.get('date') or '')):
            amount = _number(entry.get('amount'), 0)
            typ = str(entry.get('type') or '').lower()
            if typ in ('release', 'liberacao', 'liberação', 'payment', 'utilizacao', 'utilização'):
                amount = -abs(amount)
            else:
                amount = amount if typ == 'opening' else abs(amount)
            entries.append({'date': _date(entry.get('date')), 'v': round(amount, 2), 'type': typ or 'reserve'})
        reserve = round(sum(e['v'] for e in entries if e['v'] > 0) - sum(abs(e['v']) for e in entries if e['v'] < 0), 2)
        paid_payment = annual_payments.get(aid)
        item = {
            'id': row.get('id'),
            'base': _number(row.get('base'), 0),
            'reference': str(row.get('reference') or '')[:7],
            'date': _date(row.get('due_date')),
            'override': None if row.get('override') in (None, '') else _number(row.get('override'), 0),
            'reserve': reserve,
            'entries': entries,
        }
        if paid_payment:
            item.update(paid=_date(paid_payment.get('payment_date')) or '', paidValue=_number(paid_payment.get('amount'), 0), source=_payment_label(paid_payment), payer=_text(paid_payment.get('payer')), payment_source=_text(paid_payment.get('source')))
            reserve_used = _number(paid_payment.get('reserve_used'), 0)
            if reserve_used and not any(e['type'] == 'payment' for e in entries):
                item['reserve'] = round(item['reserve'] - reserve_used, 2)
                item['entries'].append({'date': _date(paid_payment.get('payment_date')), 'v': -reserve_used, 'type': 'payment'})
        if paid_payment:
            item.update(_transaction(paid_payment))
        state['annuals'].append(item)

    reversals = []
    for row in _rows(tables, 'reversals'):
        if isinstance(row, dict):
            reversals.append({'id': row.get('id'), 'payment_id': row.get('payment_id'), 'date': _date(row.get('date')), 'reason': _text(row.get('reason')), 'metadata': row.get('metadata')})
    state['reversals'] = reversals

    defaults = blank()['settings']
    settings = dict(defaults)
    key_types = {'incc': float, 'advance': float, 'financing': float, 'feeRate': float, 'extra': float, 'horizon': int}
    for row in _rows(tables, 'settings'):
        if not isinstance(row, dict) or row.get('key') is None:
            continue
        key = str(row.get('key'))
        if key in key_types:
            value = _number(row.get('value'), settings.get(key, 0))
            settings[key] = int(value) if key_types[key] is int else float(value)
    state['settings'] = settings
    return state


def _transaction(payment):
    raw = payment.get('transaction_metadata')
    try:
        meta = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    if not isinstance(meta, dict):
        return {}
    return meta if 'tx' in meta else {'tx': meta}


def load_data(repository=None):
    if repository is None:
        repository = GoogleSheetsRepository()
    response = repository.get_state()
    state = tables_to_state(response['tables'], response['revision'])
    return state, response['revision']


def state_to_tables(state, original):
    """Merge changes into the original relational snapshot, preserving provenance."""
    baseline = tables_to_state(original)
    result = deepcopy(original)
    def rows(name):
        return result.setdefault(name, [])
    def upsert(name, key, value, fields):
        row = next((r for r in rows(name) if r.get(key) == value), None)
        if row is None:
            row = {key: value}
            rows(name).append(row)
        row.update(fields)
        return row
    def children(name, fk, parent, current, previous, encode):
        if current == previous:
            return
        old = [r for r in rows(name) if r.get(fk) == parent]
        remaining = old[:]
        new = []
        for entry in current:
            fields = encode(entry)
            match = next((r for r in remaining if all(r.get(k) == v for k,v in fields.items())), None)
            if match is not None:
                remaining.remove(match)
                new.append(match)
            else:
                new.append({'id': uuid4().hex, fk: parent, 'source': 'app', **fields})
        result[name] = [r for r in rows(name) if r.get(fk) != parent] + new
    def previous(group, key, value):
        return next((r for r in baseline[group] if r.get(key) == value), {})
    def pay(rt, ref, current, old, amount, date_key):
        active = next((r for r in rows('payments') if r.get('reference_type') == rt and r.get('reference_id') == ref and str(r.get('status')).lower() == 'active'), None)
        if all(current.get(k)==old.get(k) for k in (date_key,'source','tx','used','v','paidValue')):
            return
        if not current.get(date_key):
            if active:
                active['status'] = 'reversed'
                rev = next((r for r in reversed(state.get('reversals', [])) if 'payment' in r and r['payment'] == old), None)
                rows('reversals').append(dict(id=uuid4().hex, payment_id=active['id'], date=today(), reason=(rev or {}).get('reason', 'Correção de pagamento histórico'), metadata=json.dumps(rev or old, ensure_ascii=False)))
            return
        tx = current.get('tx') or {}
        label = current.get('source', '')
        source, _, payer = label.partition(' · ')
        if active and not tx:
            source = active.get('source')
            payer = label
        fields = dict(reference_type=rt, reference_id=ref, payment_date=current[date_key], amount=amount, source=source, payer=payer or (current.get('payer') if not tx else None) or None, account_id=tx.get('accountId'), reserve_used=tx.get('used', current.get('used', 0)), actual_debit=tx.get('actualDebit', 0), already_reflected=bool(tx and not tx.get('actualDebit') and (tx.get('used') or source == 'account')), status='active', transaction_metadata=json.dumps({'tx':tx, **({'prior':current['prior']} if 'prior' in current else {})}, ensure_ascii=False) if tx else None)
        if active:
            if not tx:
                for k in ('account_id','reserve_used','actual_debit','already_reflected','transaction_metadata'):
                    fields.pop(k, None)
            active.update(fields)
        else:
            rows('payments').append(dict(id=uuid4().hex, created_at=datetime.now().isoformat(), provenance='app', **fields))
    for a in state['accounts']:
        old = previous('accounts','id',a['id'])
        if a != old:
            upsert('accounts','id',a['id'],dict(name=a['name'],bank=a.get('bank',''),active=True) if not old else dict(name=a['name'],bank=a.get('bank','')))
            children('account_balances','account_id',a['id'],a['hist'],old.get('hist',[]),lambda h:dict(date=h.get('date'),balance=h['v']))
    for g in state['goals']:
        old = previous('goals','id',g['id'])
        if g != old:
            upsert('goals','id',g['id'],dict(name=g['name'],category=g['cat'],subcategory=g.get('sub'),budget=g['budget'],contracted_value=g.get('contract'),monthly_target=g.get('monthly',0),supplier=g.get('supplier'),status=g['status']))
        children('goal_reservations','goal_id',g['id'],g['entries'],old.get('entries',[]),lambda e:dict(date=e.get('date'),type=e.get('type','reserve'),amount=abs(e['v']) if e.get('type')!='opening' else e['v']))
        for i,p in enumerate(g['parts'],1):
            op = next((x for x in old.get('parts',[]) if x['id']==p['id']),{})
            if not op or any(p.get(k)!=op.get(k) for k in ('date','v')):
                upsert('goal_installments','id',p['id'],dict(goal_id=g['id'],installment=i,due_date=p.get('date'),amount=p['v']))
            pay('goal',p['id'],p,op,p['v'],'paid')
    for w in state['work']:
        old = previous('work','month',w['month'])
        row = next((r for r in rows('construction') if str(r.get('month'))[:7]==w['month']),None)
        if w != old:
            fields = {k:w.get(k) for k in ('month','due_date','incc','base','monthly','work','debt','fee')}
            fields.update({k+'_confirmed':bool(w.get(k+'Confirmed',False)) for k in ('work','debt','fee')})
            row = upsert('construction','id',row['id'] if row else uuid4().hex,fields)
        if row:
            for k in ('monthly','fee'):
                p=w.get('pay',{}).get(k,{})
                pay(k,row['id'],p,old.get('pay',{}).get(k,{}),p.get('v',0),'date')
    for a in state['annuals']:
        old=previous('annuals','id',a['id'])
        if a!=old:
            upsert('annual_installments','id',a['id'],dict(due_date=a['date'],base=a['base'],reference=a['reference'],override=a.get('override')))
        children('annual_reservations','annual_id',a['id'],a.get('entries',[]),old.get('entries',[]),lambda e:dict(date=e.get('date'),type=e.get('type','reserve'),amount=e['v'] if e.get('type')=='opening' else abs(e['v'])))
        pay('annual',a['id'],a,old,a.get('paidValue',0),'paid')
    for k,v in state['settings'].items():
        if v!=baseline['settings'].get(k):
            upsert('settings','key',k,{'value':v})
    return result


def save_state(repository, tables, revision, operation_id):
    try:
        response = requests.post(repository.url, json=dict(action='save_state',token=repository.token,tables=tables,revision=revision,operation_id=operation_id),timeout=repository.timeout,verify=repository.verify_ssl)
        response.raise_for_status()
        data=response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RepositoryError('Gravação não confirmada. Sincronize antes de repetir.') from exc
    if not isinstance(data,dict) or not data.get('ok'):
        code=data.get('error') if isinstance(data,dict) else None
        raise RepositoryError('Conflito de revisão. Atualize os dados.' if code=='REVISION_CONFLICT' else 'Gravação recusada: '+str(code))
    return data
