import { format, parseISO, startOfWeek, startOfMonth, startOfYear, addDays } from 'date-fns';

export function toKobo(text) {
    const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(text.trim());
    if (!match) return null;
    const amount = BigInt(match[1]) * 100n + BigInt((match[2] || '').padEnd(2, '0'));
    return amount > 0n && amount <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(amount) : null;
}

export function money(amount) {
    if (!Number.isSafeInteger(amount)) return 'Outside display range';
    const kobo = BigInt(Math.abs(amount));
    return (amount < 0 ? '−₦' : '₦') + (kobo / 100n).toLocaleString('en-NG') + '.' + String(kobo % 100n).padStart(2, '0');
}

export function range(day, period) {
    const date = parseISO(day);
    const start = { Day: date, Week: startOfWeek(date, { weekStartsOn: 1 }),
        Month: startOfMonth(date), Year: startOfYear(date) }[period];
    return { start_date: format(start, 'yyyy-MM-dd'), end_date: day };
}

export const nextDay = day => format(addDays(parseISO(day), 1), 'yyyy-MM-dd');
