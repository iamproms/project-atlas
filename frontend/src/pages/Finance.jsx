import { useAuth } from '../context/AuthContext';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDownLeft, ArrowUpRight, ArrowLeftRight, Plus } from 'lucide-react';
import { money, toKobo } from '../utils/capture';
import { Read, WriteError, useRead, useWrite } from './captureData';

const uuid = () => crypto.randomUUID();
const decimal = value => value == null ? '' : (BigInt(value) / 100n) + '.' + String(BigInt(value) % 100n).padStart(2, '0');
const allowZero = value => /^0+(\.0{1,2})?$/.test(value.trim()) ? 0 : toKobo(value);
const balance = value => value == null ? 'Unconfirmed' : money(value);
const kinds = { expense: ArrowUpRight, income: ArrowDownLeft, transfer: ArrowLeftRight };
const locked = action => action.isPending || (action.isError && (!action.error.response || action.error.response.status >= 500));

function AccountForm({ account, today, close, first }) {
    const action = useWrite();
    const [amount, setAmount] = useState(decimal(account?.opening_kobo));
    const confirmed = account?.opening_kobo != null;
    function submit(e) {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        const data = {
            operation_id: uuid(), id: account?.id || uuid(), expected_revision: account?.revision || 0,
            name: form.get('name'), group_name: form.get('group')?.trim() || null,
            classification: form.get('classification'), archived: form.has('archived'),
            opening_day: amount ? form.get('day') : null, opening_kobo: amount ? allowZero(amount) : null,
        };
        action.mutate({ path: 'finance/accounts', data }, { onSuccess: close });
    }
    return <section><h2>{account ? 'Edit account' : 'Add payment account'}</h2>
        <form onSubmit={submit}>
            <fieldset className="grid gap-3 min-w-0" disabled={locked(action)}>
                <label>Account name<input name="name" required maxLength={100} defaultValue={account?.name} placeholder="Kuda" /></label>
                <label>Use for<select name="classification" defaultValue={account?.classification}>
                    <option value="spending">Spending</option><option value="savings">Savings</option>
                </select></label>
                <label>Group (optional)<input name="group" maxLength={100} placeholder="e.g. PiggyVest" defaultValue={account?.group_name || ''} /></label>
                <label>Opening balance (₦)<input value={amount} onChange={e => setAmount(e.target.value)}
                    inputMode="decimal" readOnly={confirmed} placeholder="Leave blank if unknown" /></label>
                {amount && <label>Opening date<input type="date" name="day" required max={today} readOnly={confirmed}
                    defaultValue={account?.opening_day || today.slice(0, 4) + '-01-01'} /></label>}
                {!confirmed && <small>Enter the balance before your first entry, including zero. You can confirm later.</small>}
                {account && <label className="row"><input type="checkbox" name="archived" defaultChecked={account.archived} /> Archived</label>}
            </fieldset>
            <button className="primary" disabled={locked(action) || (!!amount && allowZero(amount) == null)}>Save account</button>
            {!first && <button type="button" disabled={locked(action)} onClick={close}>Cancel</button>}
            <WriteError action={action} onSuccess={close} />
        </form>
    </section>;
}

function Reconcile({ account, close }) {
    const action = useWrite();
    const [amount, setAmount] = useState('');
    const actual = allowZero(amount);
    const difference = actual == null ? null : actual - account.balance_kobo;
    function submit(e) {
        e.preventDefault();
        if (!difference) return;
        action.mutate({ path: 'finance/reconcile', data: {
            operation_id: uuid(), id: uuid(), account_id: account.id, expected_kobo: account.balance_kobo,
            actual_kobo: actual, reason: new FormData(e.currentTarget).get('reason'),
        } }, { onSuccess: close });
    }
    return <section><h2>Reconcile {account.name}</h2>
        <p>Recorded {balance(account.balance_kobo)}. Sync your devices and enter any missing transactions first.</p>
        <form onSubmit={submit}>
            <label>Actual balance (₦)<input required inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)} /></label>
            {difference != null && <small>{difference ? 'Adjustment ' + money(difference) : 'Balances match'}</small>}
            <label>Reason<input name="reason" required maxLength={255} /></label>
            <button className="primary" disabled={!difference || locked(action)}>Confirm adjustment</button>
            <button type="button" disabled={locked(action)} onClick={close}>Cancel</button>
            <WriteError action={action} onSuccess={close} />
        </form>
    </section>;
}

function QuickEntry({ accounts, categories, income, entry, close }) {
    const action = useWrite();
    const { user } = useAuth();
    const key = type => 'atlas:quick:' + user.id + ':' + type;
    function preferences(type) {
        let choice;
        try { choice = JSON.parse(sessionStorage.getItem(key(type))); } catch { /* Storage may be disabled. */ }
        const options = type === 'income' ? income : categories;
        return {
            source: accounts.find(a => a.id === choice?.source)?.id,
            category: options.includes(choice?.category) ? choice.category : type === 'income' ? income[0] : 'Food',
            destination: choice?.destination,
        };
    }
    const [kind, setKind] = useState(entry?.type || 'expense');
    const [source, setSource] = useState(() => entry?.account_id || preferences(kind).source || accounts[0]?.id);
    const [amount, setAmount] = useState(decimal(entry?.amount_kobo));
    const [fee, setFee] = useState(decimal(entry?.fee_kobo));
    const [selected, setSelected] = useState(() => entry?.category || preferences(kind).category);
    const [custom, setCustom] = useState('');
    const [memo, setMemo] = useState(entry?.description || '');
    const options = kind === 'expense' ? categories : income;
    const name = selected || custom.trim();
    const category = options.find(c => c.toLowerCase() === name.toLowerCase()) || name;
    const transfer = kind === 'transfer';
    const destinations = accounts.filter(a => a.id !== source);
    const canSave = !!toKobo(amount) && accounts.some(a => a.id === source) &&
        (transfer ? destinations.length && (!fee || allowZero(fee) != null) : !!category);
    function saved(data) {
        if (entry) return close();
        try {
            sessionStorage.setItem(key(kind), JSON.stringify({ source, category: data.category, destination: data.destination_id }));
        } catch { /* The transaction is already saved. */ }
        setAmount(''); setMemo(''); setFee('');
        if (!transfer) { setSelected(category); setCustom(''); }
    }
    function submit(e) {
        e.preventDefault();
        if (!canSave) return;
        const form = new FormData(e.currentTarget);
        const data = {
            operation_id: uuid(), id: uuid(), type: kind, amount_kobo: toKobo(amount),
            description: memo, account_id: source, occurred_at: entry?.occurred_at || new Date().toISOString(),
            ...(transfer ? { destination_id: form.get('destination'), fee_kobo: fee ? allowZero(fee) : 0 } : { category }),
        };
        action.mutate(entry ? { path: 'finance/correct', data: {
            id: entry.id, expected_revision: entry.revision, operation_id: uuid(), replacement: data,
            reason: form.get('reason').trim() || 'Edited transaction',
        } } : { path: 'finance/transactions', data }, { onSuccess: () => saved(data) });
    }
    return <section><h2>{entry ? 'Edit transaction' : 'Quick entry'}</h2>
        <form onSubmit={submit}>
            <fieldset disabled={locked(action)} className="grid gap-3 min-w-0">
                <div className="kinds">{Object.entries(kinds).map(([type, Icon]) =>
                    <button type="button" key={type} aria-pressed={kind === type} onClick={() => {
                        if (kind === type) return;
                        const choice = preferences(type);
                        setKind(type); setSelected(choice.category); setCustom('');
                        if (!entry && choice.source) setSource(choice.source);
                    }}><Icon size={15} />{type}</button>)}</div>
                <label>Amount (₦)<input inputMode="decimal" required placeholder="0.00" value={amount}
                    onChange={e => setAmount(e.target.value)} /></label>
                {amount && !toKobo(amount) && <small>Enter a positive amount with up to two decimal places.</small>}
                <label>{transfer ? 'From' : kind === 'income' ? 'Received in' : 'Payment account'}
                    <select value={source} onChange={e => setSource(e.target.value)} required>
                        {accounts.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
                    </select></label>
                {transfer ? <>
                    {destinations.length ? <label>To<select name="destination" required key={source} defaultValue={entry?.destination_id || preferences(kind).destination}>
                        {destinations.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
                    </select></label> : <small>Add another account to transfer funds.</small>}
                    <label>Transfer fee (₦, optional)<input inputMode="decimal" value={fee} placeholder="0.00" onChange={e => setFee(e.target.value)} /></label>
                </> : <>
                    <label>Category<select aria-label="Category" value={selected} onChange={e => setSelected(e.target.value)}>
                        {options.map(c => <option key={c}>{c}</option>)}
                        <option value="">+ Add category</option>
                    </select></label>
                    {!selected && <label>New category<input required maxLength={50} autoFocus
                        value={custom} onChange={e => setCustom(e.target.value)} placeholder="e.g. Pet care" />
                        <small>{category && options.includes(category) ? 'Using existing category ' + category :
                            'Saved with this transaction and available next time.'}</small></label>}
                </>}
                <label>Description (optional)<input value={memo} onChange={e => setMemo(e.target.value)} maxLength={255} /></label>
                {entry && <label>Reason for edit (optional)<input name="reason" maxLength={255} /></label>}
            </fieldset>
            <button className="primary" disabled={locked(action) || !canSave}>{entry ? 'Save changes' : 'Save ' + kind}</button>
            {entry && <button type="button" onClick={close} disabled={locked(action)}>Cancel</button>}
            <WriteError action={action} onSuccess={() => saved(action.variables.data)} />
            {action.isSuccess && !amount && <small role="status">Saved</small>}
        </form>
    </section>;
}

function History({ dates, accounts, open }) {
    const [offset, setOffset] = useState(0);
    const rows = useRead('finance/transactions', { ...dates, limit: 21, offset });
    const action = useWrite();
    const account = id => accounts.find(a => a.id === id)?.name;
    function reverse(entry) {
        const label = entry.description || entry.category || entry.type;
        if (!window.confirm(`Remove “${label}” (${money(entry.amount_kobo)}) from ${account(entry.account_id)}?` +
            (entry.fee_kobo ? ' The transfer fee will also be removed.' : '') +
            ' Balances and totals will update. The original stays in your audit records.')) return;
        const reason = 'Removed from transaction history';
        action.mutate({ path: 'finance/correct', data: {
            operation_id: uuid(), id: entry.id, expected_revision: entry.revision, reason,
        } });
    }
    return <section><h2>Transaction history</h2>
        <Read query={rows}>{list => <>
            {!list.length && <p>No transactions in this period.</p>}
            {list.slice(0,20).map(entry => <div className="transaction" key={entry.id}>
                <span className="movement"><span>{entry.description || entry.category || entry.type}</span>
                    <strong>{['expense','debit'].includes(entry.type) ? '−' : entry.type === 'transfer' ? '↔ ' : '+'}{money(entry.amount_kobo)}</strong>
                </span><small>{entry.day} · {entry.category} · {account(entry.account_id)}
                    {entry.destination_id && ' → ' + account(entry.destination_id)}
                    {!!entry.fee_kobo && ' · Fee ' + money(entry.fee_kobo)}</small>
                <div className="transaction-actions">{kinds[entry.type] && <button onClick={() => open({ entry })}>Edit</button>}
                    <button disabled={locked(action)} onClick={() => reverse(entry)}>Remove</button></div>
            </div>)}
            {offset > 0 && <button onClick={() => setOffset(offset-20)}>Previous</button>}
            {list.length > 20 && <button onClick={() => setOffset(offset+20)}>Next</button>}
        </>}</Read>
        <WriteError action={action} />
        <p><Link to="/expenses">View earlier expenses</Link></p>
    </section>;
}

function AccountList({ accounts, open, current }) {
    const groups = new Map();
    for (const a of accounts) {
        const key = a.group_name || '';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(a);
    }
    return <section><header><h2>Accounts</h2>
        <button onClick={() => open({ setup: true })}><Plus size={15} />Add account</button></header>
        {[...groups].map(([label, members]) => <div key={label}>
            {label && <h3 className="movement"><span>{label}</span><span>{members.some(a => a.balance_kobo == null)
                ? 'Unconfirmed' : money(members.reduce((n,a) => n + a.balance_kobo, 0))}</span></h3>}
            {members.map(a => <details key={a.id}>
                <summary><span className="movement"><span>{a.name}</span><span>{balance(a.balance_kobo)}</span></span>
                    <small>{a.archived ? 'Archived' : a.classification === 'savings' ? 'Savings' : 'Spending'}</small></summary>
                <div className="row">
                    <button onClick={() => open({ setup: true, account: a })}>{a.opening_day ? 'Edit account' : 'Set opening balance'}</button>
                    {current && a.opening_day && !a.archived && <button onClick={() => open({ reconcile: a })}>Reconcile</button>}
                </div>
            </details>)}
        </div>)}
    </section>;
}

export default function Finance({ dates, today, categories, children }) {
    const report = useRead('finance/summary', dates);
    const [mode, setMode] = useState({});
    function open(next) {
        setMode(next);
        document.getElementById('finance-entry')?.scrollIntoView({ block: 'start' });
    }
    const close = () => setMode({});
    return <Read query={report}>{data => {
        const active = data.accounts.filter(a => !a.archived);
        const current = data.as_of === today;
        return <>
            <section className="balances">
                <div><small>Total balance</small><strong>{balance(data.total_kobo)}</strong></div>
                <div><small>Available for spending</small><strong>{balance(data.available_kobo)}</strong></div>
                <div><small>Savings and reserves</small><strong>{balance(data.savings_kobo)}</strong></div>
                {!data.complete && <small className="coverage">Set an opening balance for each unconfirmed account to see totals. Enter zero if you started with ₦0.</small>}
            </section>
            <div className="columns finance">
                <div id="finance-entry">
                    {!current && <p>New entries are recorded today. The balances shown are for {data.as_of}.</p>}
                    {mode.reconcile ? <Reconcile account={mode.reconcile} close={close} /> :
                        mode.setup || !active.length ? <AccountForm key={mode.account?.id || 'new'} first={!active.length}
                            account={mode.account} today={today} close={close} /> :
                        <QuickEntry key={mode.entry?.id || 'new'} accounts={active} categories={categories}
                            income={data.income_categories} entry={mode.entry} close={close} />}
                    <AccountList accounts={data.accounts} current={current} open={open} />
                </div>
                <div>
                    <section><h2>Period activity</h2>
                        {[['Income', data.income_kobo], ['Expenses', data.spending_kobo], ['Net flow', data.net_kobo],
                            ['Opening balances', data.openings_kobo], ['Adjustments', data.adjustments_kobo]]
                            .map(([name, value], i) => (i < 3 || !!value) && <div className="entry" key={name}><span>{name}</span><strong>{money(value)}</strong></div>)}
                        <small>Transfers between accounts only affect spending when a fee is charged.</small>
                    </section>
                    <History key={dates.start_date+dates.end_date} dates={dates} accounts={data.accounts} open={open} />
                    {children}
                </div>
            </div>
        </>;
    }}</Read>;
}
