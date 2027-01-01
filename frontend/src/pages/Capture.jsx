import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { format, parseISO } from 'date-fns';
import { Check, Download, Plus } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import api from '../api/client';
import { money, nextDay, range, toKobo } from '../utils/capture';
import './capture.css';

const uuid = () => crypto.randomUUID();
const sections = ['morning', 'afternoon', 'evening'];
const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const titles = { '/': 'Today', '/routines': 'Routines', '/finance': 'Finance', '/review': 'Review' };
const pretty = day => format(parseISO(day), 'EEE, d MMM yyyy');

function useRead(path, params, options = {}) {
    const { user } = useAuth();
    return useQuery({
        queryKey: ['capture', user.id, path, params],
        queryFn: async ({ signal }) => (await api.get('/v2/' + path, { params, signal })).data,
        retry: 1, ...options,
    });
}

function useWrite() {
    const cache = useQueryClient();
    return useMutation({
        mutationFn: ({ path, data, method = 'post' }) => api({ method, url: '/v2/' + path, data }),
        retry: (attempt, error) => attempt < 1 && (!error.response || error.response.status >= 500),
        onSettled: () => cache.invalidateQueries({ queryKey: ['capture'] }),
    });
}

function Read({ query, children }) {
    if (query.isError) return <p role="alert">Couldn’t load records. <button onClick={() => query.refetch()}>Retry</button></p>;
    if (query.isPending) return <p role="status">Loading…</p>;
    return children(query.data);
}

function WriteError({ action, onSuccess }) {
    if (!action.error) return null;
    const response = action.error.response;
    if (!response || response.status >= 500) return <p role="alert">Save unconfirmed.{' '}
        <button type="button" onClick={() => action.mutate(action.variables, { onSuccess })}>Retry same save</button>
    </p>;
    const detail = response.data?.detail;
    return <p role="alert">{typeof detail === 'string' ? detail : response.status === 409
        ? 'Another edit was saved first. Check the latest record before trying again.'
        : 'Check your entries and try again.'}</p>;
}

function Checklist({ day, today }) {
    const query = useRead('routines', { date: day });
    const action = useWrite();
    function change(item, state) {
        action.mutate({ method: 'put', path: 'routine-occurrences/' + item.schedule.item_id + '/' + day,
            data: { operation_id: uuid(), expected_revision: item.revision, state,
                completed_at: state === 'completed' && day === today ? new Date().toISOString() : null } });
    }
    return <section>
        <header><h2>Daily routine</h2><Link to="/routines">Edit schedule</Link></header>
        <Read query={query}>{({ items }) => {
            const done = items.filter(i => i.state === 'completed').length;
            if (!items.length) return <p>Nothing scheduled. <Link to="/routines">Add a routine</Link></p>;
            return <>
                <p>{done} of {items.length} completed</p>
                <div className="track" aria-hidden>{items.map(i =>
                    <span key={i.schedule.item_id} className={i.state} />)}</div>
                {sections.map(section => {
                    const group = items.filter(i => i.schedule.section === section);
                    return group.length > 0 && <div key={section}>
                        <h3>{section}</h3>
                        {group.map(item => {
                            const { schedule, state } = item;
                            return <div className="entry" key={schedule.item_id}>
                                <button className="tick" aria-pressed={state === 'completed'} disabled={action.isPending}
                                    onClick={() => change(item, state === 'completed' ? 'unrecorded' : 'completed')}>
                                    <span>{state === 'completed' && <Check size={16} />}</span>
                                    {schedule.name}{schedule.due && <small>{schedule.due}</small>}
                                </button>
                                {state !== 'completed' && <button disabled={action.isPending}
                                    onClick={() => change(item, state === 'missed' ? 'unrecorded' : 'missed')}>
                                    {state === 'missed' ? 'Missed · Undo' : 'Mark missed'}
                                </button>}
                            </div>;
                        })}
                    </div>;
                })}
            </>;
        }}</Read>
        <WriteError action={action} />
    </section>;
}

function ScheduleForm({ item, today, close }) {
    const action = useWrite();
    const min = item ? nextDay(item.effective >= today ? item.effective : today) : today;
    function submit(event) {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const data = { item_id: item?.item_id ?? uuid(), operation_id: uuid(),
            expected_revision: item?.revision ?? 0, name: form.get('name'), section: form.get('section'),
            due: form.get('due') || null, effective: form.get('effective'), order: Number(form.get('order')),
            weekdays: form.getAll('weekday').map(Number), retired: form.has('retired') };
        action.mutate({ path: 'routine-items', data }, { onSuccess: close });
    }
    return <section><h2>{item ? 'Change schedule' : 'New routine'}</h2>
        <form onSubmit={submit}>
            <label>Routine name<input required name="name" maxLength={255} defaultValue={item?.name} /></label>
            <div className="pair">
                <label>Section<select name="section" defaultValue={item?.section}>{sections.map(s =>
                    <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</select></label>
                <label>Time (optional)<input type="time" name="due" defaultValue={item?.due ?? ''} /></label>
            </div>
            <fieldset><legend>Repeat on</legend><div className="weekdays">
                {weekdays.map((name, i) => <label key={name}>{name}
                    <input name="weekday" type="checkbox" value={i+1} defaultChecked={!item || item.weekdays.includes(i+1)} />
                </label>)}
            </div></fieldset>
            <div className="pair">
                <label>Effective from<input type="date" required name="effective" min={min} defaultValue={min} /></label>
                <label>Display order<input type="number" required name="order" defaultValue={item?.order ?? 0} /></label>
            </div>
            {item && <label className="row"><input type="checkbox" name="retired" defaultChecked={item.retired} /> Retire from this date</label>}
            <button className="primary" disabled={action.isPending}>Save schedule</button>
            {item && <button type="button" onClick={close}>Cancel</button>}
            <WriteError action={action} onSuccess={close} />
        </form>
    </section>;
}

function Routines({ today }) {
    const query = useRead('routine-items');
    const [edit, setEdit] = useState(null);
    const [version, setVersion] = useState(0);
    function close() { setEdit(null); setVersion(v => v+1); }
    return <div className="columns"><section><h2>Latest schedules</h2>
        <Read query={query}>{items => items.length ? items.map(item =>
            <div className="entry" key={item.item_id}>
                <div>{item.name}<small>{item.retired ? 'Retired' : item.weekdays.slice().sort().map(n => weekdays[n-1]).join(' ')}
                    {' · '}{item.section} {item.due} · from {item.effective}</small></div>
                <button onClick={() => setEdit(item)}>Edit</button>
            </div>) : <p>Add your first routine and choose the days it repeats.</p>}</Read>
        <p><Link to="/habits">View earlier habits</Link></p>
    </section>
    <ScheduleForm key={edit?.item_id ?? version} item={edit} today={today} close={close} /></div>;
}

function ExpenseForm({ accounts, categories = ['Food'] }) {
    const [selected, setSelected] = useState('Food');
    const [custom, setCustom] = useState('');
    const name = selected || custom.trim();
    const category = categories.find(c => c.toLowerCase() === name.toLowerCase()) || name;
    const action = useWrite();
    const [adding, setAdding] = useState(false);
    const [amount, setAmount] = useState('');
    const [description, setDescription] = useState('');
    const [account, setAccount] = useState('');
    const create = adding || !accounts.length;
    const pending = action.isPending || (action.isError && (!action.error.response || action.error.response.status >= 500));
    function saved(response) {
        if (response.data.account_id) {
            setAmount(''); setDescription(''); setCustom(''); setSelected(response.data.category);
        }
        else { setAdding(false); setAccount(response.data.id); }
    }
    function submit(event) {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const base = { operation_id: uuid(), id: uuid() };
        if (create) action.mutate({ path: 'accounts', data: { ...base, name: form.get('name') } }, { onSuccess: saved });
        else if (toKobo(amount)) action.mutate({ path: 'transactions', data: {
            ...base, amount_kobo: toKobo(amount), category, description: form.get('description'),
            account_id: form.get('account'), occurred_at: new Date().toISOString(),
        } }, { onSuccess: saved });
    }
    return <section><h2>{create ? 'Add payment account' : 'Quick expense'}</h2>
        <form onSubmit={submit}>
            <fieldset disabled={pending} className="grid gap-3 min-w-0">
            {create ? <label>Account name<input name="name" required maxLength={100} placeholder="Cash" /></label> : <>
                <label>Amount (₦)<input inputMode="decimal" required placeholder="0.00" value={amount}
                    onChange={e => setAmount(e.target.value)} /></label>
                {amount && !toKobo(amount) && <small>Enter a positive amount with up to two decimal places.</small>}
                <label>Description (optional)<input name="description" value={description} onChange={e => setDescription(e.target.value)} maxLength={255} /></label>
                <label>Category<select value={selected} onChange={e => setSelected(e.target.value)}>
                    {categories.map(c => <option key={c} value={c}>{c}</option>)}
                    <option value="">+ Add category</option>
                </select></label>
                {!selected && <label>New category<input required maxLength={50} autoFocus
                    value={custom} onChange={e => setCustom(e.target.value)} placeholder="e.g. Pet care" />
                    <small>{category && categories.includes(category) ? `Using existing category: ${category}` :
                        'Saved with this expense and available next time.'}</small></label>}
                <label>Payment account<select name="account" value={account || accounts[0].id} onChange={e => setAccount(e.target.value)}>
                    {accounts.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
            </>}
            </fieldset>
            <button className="primary" disabled={pending || (!create && (!category || !toKobo(amount)))}>
                {action.isPending ? 'Saving…' : create ? 'Save account' : 'Save expense'}</button>
            {!!accounts.length && <button type="button" disabled={pending} onClick={() => { action.reset(); setAdding(!adding); }}>
                {adding ? 'Cancel' : 'Add account'}</button>}
            <WriteError action={action} onSuccess={saved} />
            {action.isSuccess && !amount && <small role="status">Saved</small>}
        </form>
    </section>;
}

function Spending({ dates, quick = false }) {
    const query = useRead('reports/finance', dates);
    return <section><header><h2>Recorded spending</h2>
        {quick && <Link to="/finance"><Plus size={16} /> Expense</Link>}</header>
        <Read query={query}>{report => <>
            <div className="figure">{money(report.total_kobo)}</div>
            <small>{report.count} {report.count === 1 ? 'purchase' : 'purchases'}</small>
            {Object.entries(report.by_category_kobo).sort((a,b) => b[1]-a[1]).map(([name, value]) =>
                <div className="entry" key={name}><div className="category">{name}
                    <div style={{ width: (value / report.total_kobo * 100) + '%' }} /></div>
                    <span>{money(value)}</span></div>)}
        </>}</Read>
    </section>;
}

function Ledger({ dates, accounts }) {
    const [offset, setOffset] = useState(0);
    const rows = useRead('transactions', { ...dates, limit: 21, offset });
    return <section><h2>Expense history</h2>
        <Read query={rows}>{list => <>
            {!list.length && <p>No expenses in this period.</p>}
            {list.slice(0,20).map(entry => <div className="entry" key={entry.id}>
                <div>{entry.description}<small>{entry.day} · {entry.category} · {accounts.find(a => a.id === entry.account_id)?.name}</small></div>
                <span>{money(entry.amount_kobo)}</span>
            </div>)}
            {offset > 0 && <button onClick={() => setOffset(offset-20)}>Previous</button>}
            {list.length > 20 && <button onClick={() => setOffset(offset+20)}>Next</button>}
        </>}</Read>
        <p><Link to="/expenses">View earlier expenses</Link></p>
    </section>;
}

function Review({ dates }) {
    const report = useRead('reports/habits', dates);
    const download = useMutation({ mutationFn: async () => {
        const { data } = await api.get('/v2/export', { responseType: 'blob' });
        const link = document.createElement('a');
        link.href = URL.createObjectURL(data);
        link.download = 'atlas-capture.json';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } });
    return <div className="columns"><section>
        <h2>Routine history</h2>
        <Read query={report}>{({ days, totals }) => <>
            <div className="figure">{totals.completed} of {totals.scheduled} completed</div>
            <p>{totals.missed} missed · {totals.unrecorded} not recorded</p>
            {days.slice().reverse().map(day => <details key={day.date}>
                <summary>{pretty(day.date)} · {day.items.length
                    ? day.items.filter(i => i.state === 'completed').length + ' of ' + day.items.length
                    : 'Unscheduled'}</summary>
                {day.items.map(i => <div className="entry" key={i.item_id}>{i.name}
                    <span>{i.state === 'unrecorded' ? 'Not recorded' : i.state}</span></div>)}
                <Link to={'/?day=' + day.date}>Review this day</Link>
            </details>)}
        </>}</Read>
    </section><div><Spending dates={dates} />
        <section><h2>Personal export</h2><p>All Atlas 2.0 schedules, routine records, accounts and expenses in JSON.</p>
            <button className="primary" disabled={download.isPending} onClick={() => download.mutate()}><Download size={16} /> Download records</button>
            {download.isError && <p role="alert">Download failed. Try again.</p>}
        </section>
    </div></div>;
}

function Workspace({ path, today, timezone, categories }) {
    const [period, setPeriod] = useState(path === '/' ? 'Day' : 'Month');
    const initial = new URLSearchParams(window.location.search).get('day');
    const [selected, setSelected] = useState(initial && /^\d{4}-\d\d-\d\d$/.test(initial) &&
        initial <= today && !isNaN(parseISO(initial)) ? initial : '');
    const day = selected || today;
    const dates = range(day, period);
    const accounts = useRead('accounts', undefined, { enabled: path === '/finance' });
    return <>
        <header><h1>{path === '/' && day !== today ? 'Daily history' : titles[path]}</h1>
            {path !== '/routines' && <div className="controls">
                {path !== '/' && <select aria-label="Period" value={period} onChange={e => setPeriod(e.target.value)}>
                    {['Day','Week','Month','Year'].map(p => <option key={p}>{p}</option>)}
                </select>}
                <input aria-label="Through date" type="date" value={day} max={today}
                    onChange={e => { if (e.target.value <= today) setSelected(e.target.value); }} />
                {selected && <button onClick={() => setSelected('')}>Today</button>}
            </div>}
        </header>
        <p>{dates.start_date !== day && pretty(dates.start_date) + ' – '}{pretty(day)} · {timezone}</p>
        {path === '/' && <div className="columns"><Checklist key={day} day={day} today={today} />
            <div><Spending dates={dates} quick /><section><h2>Earlier records</h2>
                <p>Previous habits and expenses are separate from Atlas 2.0 totals.</p>
                <Link to="/legacy">Open previous dashboard</Link></section></div></div>}
        {path === '/routines' && <Routines today={today} />}
        {path === '/finance' && <Read query={accounts}>{list => <div className="columns finance">
            <ExpenseForm accounts={list} categories={categories} /><div><Spending dates={dates} />
                <Ledger key={dates.start_date+day} dates={dates} accounts={list} /></div>
        </div>}</Read>}
        {path === '/review' && <Review dates={dates} />}
    </>;
}

export default function Capture({ path }) {
    const calendar = useRead('calendar', undefined, {
        refetchInterval: query => query.state.data?.rollover_ms ?? false,
    });
    return <div className="capture"><Read query={calendar}>{data => <Workspace path={path} {...data} />}</Read></div>;
}
