import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { format, parseISO } from 'date-fns';
import { Check, Download, Plus, GripVertical, ChevronUp, ChevronDown } from 'lucide-react';
import { useRead, useWrite, Read, WriteError } from './captureData';
import Finance from './Finance';
import api from '../api/client';
import { money, nextDay, range } from '../utils/capture';
import './capture.css';

const uuid = () => crypto.randomUUID();
const sections = ['morning', 'afternoon', 'evening', 'anytime'];
const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const titles = { '/': 'Today', '/routines': 'Routines', '/finance': 'Finance', '/review': 'Review' };
const pretty = day => format(parseISO(day), 'EEE, d MMM yyyy');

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
            due: form.get('due') || null, effective: form.get('effective'), order: item?.order ?? 0,
            weekdays: form.getAll('weekday').map(Number), retired: form.has('retired') };
        action.mutate({ path: 'routine-items', data }, { onSuccess: close });
    }
    return <section><h2>{item ? 'Change schedule' : 'New routine'}</h2>
        <form onSubmit={submit}>
            <label>Routine name<input required name="name" maxLength={255} defaultValue={item?.name} /></label>
            <div className="pair">
                <label>Section<select aria-label="Section" name="section" defaultValue={item?.section}>{sections.map(s =>
                    <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</select></label>
                <label>Time (optional)<input type="time" name="due" defaultValue={item?.due ?? ''} /></label>
            </div>
            <fieldset><legend>Repeat on</legend><div className="weekdays">
                {weekdays.map((name, i) => <label key={name}>{name}
                    <input name="weekday" type="checkbox" value={i+1} defaultChecked={!item || item.weekdays.includes(i+1)} />
                </label>)}
            </div></fieldset>
            <label>Effective from<input type="date" required name="effective" min={min} defaultValue={min} /></label>
            {item && <label className="row"><input type="checkbox" name="retired" defaultChecked={item.retired} /> Retire from this date</label>}
            <button className="primary" disabled={action.isPending}>Save schedule</button>
            {item && <button type="button" onClick={close}>Cancel</button>}
            <WriteError action={action} onSuccess={close} />
        </form>
    </section>;
}

function Routines({ today }) {
    const query = useRead('routine-items', { layout: true });
    const action = useWrite();
    const [edit, setEdit] = useState(null);
    const [drag, setDrag] = useState(null);
    const [target, setTarget] = useState(null);
    const [version, setVersion] = useState(0);
    function close() { setEdit(null); setVersion(v => v+1); }
    function move(group, from, to) {
        if (action.isPending || from < 0 || from === to || !group[to]) return;
        const expected = group.map(item => item.item_id);
        const positions = [...expected];
        positions.splice(to, 0, ...positions.splice(from, 1));
        action.mutate({ path: 'routine-order', data: {
            operation_id: uuid(), section: group[from].section, expected, positions,
        } });
    }
    function endDrag() { setDrag(null); setTarget(null); }
    function drop(event, section, group, index) {
        event.preventDefault();
        endDrag();
        if (!drag || action.isPending || section === 'retired') return;
        if (drag.section === section) {
            move(group, group.findIndex(i => i.item_id === drag.item_id), Math.min(index, group.length - 1));
            return;
        }
        action.mutate({ path: 'routine-move', data: {
            operation_id: uuid(), item_id: drag.item_id, revision: drag.revision,
            source: drag.section, destination: section, expected: group.map(i => i.item_id), index,
        } }, { onSuccess: () => { if (edit?.item_id === drag.item_id) close(); } });
    }
    return <div className="columns"><section><h2>Routine order</h2>
        <p>Drag routines within or between sections. Use the arrows to reorder. Changes apply from today onward.</p>
        <WriteError action={action} />
        <Read query={query}>{items => items.length ? [...sections, 'retired'].map(section => {
            const group = items.filter(i => (i.retired ? 'retired' : i.section) === section);
            const movable = section !== 'retired';
            if (!group.length && !movable) return null;
            const append = {
                onDragOver: event => {
                    if (!drag || !movable) return;
                    event.preventDefault();
                    setTarget({ section });
                },
                onDrop: event => drop(event, section, group, group.length),
            };
            return <div key={section} className="routine-group">
                <h3 {...append} className={target?.section === section ? 'drop-active' : ''}>{section}</h3>
                {!group.length && <div {...append} className={'drop-zone' + (target?.section === section ? ' drop-active' : '')}>
                    Drop a routine here
                </div>}
                {group.map((item, index) => {
                    const from = group.findIndex(i => i.item_id === drag?.item_id);
                    function below(event) {
                        if (from >= 0) return from < index;
                        const rect = event.currentTarget.getBoundingClientRect();
                        return event.clientY > rect.top + rect.height / 2;
                    }
                    return <div key={item.item_id} draggable={movable && !action.isPending}
                        className={'entry schedule' + (target?.id === item.item_id ? (target.below ? ' below' : ' above') : '')}
                        onDragStart={e => {
                            e.dataTransfer.setData('text/plain', item.item_id);
                            e.dataTransfer.effectAllowed = 'move';
                            setDrag(item);
                        }}
                        onDragOver={e => {
                            if (!drag || !movable) return;
                            e.preventDefault();
                            setTarget(from === index ? null : { id: item.item_id, below: below(e) });
                        }}
                        onDragEnd={endDrag}
                        onDrop={e => drop(e, section, group, index + (from < 0 && below(e) ? 1 : 0))}>
                        {movable && <GripVertical size={16} aria-hidden />}
                        <div>{item.name}<small>{item.due && item.due + ' · '}
                            {item.weekdays.length === 7 ? 'Every day' : item.weekdays.slice().sort().map(n => weekdays[n-1]).join(' ')}
                            {item.effective > today && ' · Starts ' + pretty(item.effective)}</small>
                            {item.latest.revision !== item.revision && <small>Change scheduled for {pretty(item.latest.effective)}</small>}
                        </div>
                        {movable && group.length > 1 && <>{[[-1, ChevronUp], [1, ChevronDown]].map(([step, Icon]) =>
                            <button key={step} disabled={!group[index+step] || action.isPending}
                                aria-label={'Move ' + item.name + (step < 0 ? ' up' : ' down')}
                                onClick={() => move(group, index, index+step)}><Icon size={18} /></button>)}</>}
                        <button onClick={() => setEdit(item.latest)}>Edit</button>
                    </div>;
                })}
            </div>;
        }) : <p>Add your first routine and choose the days it repeats.</p>}</Read>
        <p><Link to="/habits">View earlier habits</Link></p>
    </section>
    <ScheduleForm key={edit?.item_id ?? version} item={edit} today={today} close={close} /></div>;
}

function Spending({ dates, quick = false }) {
    const query = useRead('reports/finance', dates);
    return <section><header><h2>Recorded spending</h2>
        {quick && <Link to="/finance"><Plus size={16} /> Add</Link>}</header>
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
        <section><h2>Personal export</h2><p>Schedules, routine records, accounts, transactions and corrections in JSON.</p>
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
        {path === '/finance' && <Finance dates={dates} today={today} categories={categories}>
            <Spending dates={dates} />
        </Finance>}
        {path === '/review' && <Review dates={dates} />}
    </>;
}

export default function Capture({ path }) {
    const calendar = useRead('calendar', undefined, {
        refetchInterval: query => query.state.data?.rollover_ms ?? false,
    });
    return <div className="capture"><Read query={calendar}>{data => <Workspace path={path} {...data} />}</Read></div>;
}
