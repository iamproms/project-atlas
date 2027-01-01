import { useState } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { Monitor, Smartphone, Globe } from 'lucide-react';
import api from '../api/client';
import { useAuth } from '../context/AuthContext';

export function ConnectDesktop() {
    const { user, loading } = useAuth();
    const location = useLocation();
    const params = new URLSearchParams(location.hash.slice(1));
    const port = Number(params.get('port'));
    const challenge = params.get('challenge');
    const state = params.get('state');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState(false);
    if (!Number.isInteger(port) || port < 1024 || port > 65535 ||
        ![challenge, state].every(value => /^[A-Za-z0-9_-]{43}$/.test(value || ''))) {
        return <p className="p-8">Open Atlas on your KDE panel and choose Sign in to start a new connection.</p>;
    }
    if (loading) return <p className="p-8">Checking your session…</p>;
    if (!user) return <Navigate replace to="/login" state={{ desktop: location.hash }} />;
    async function finish(allow) {
        setBusy(true);
        setError(false);
        try {
            const callback = new URL(`http://127.0.0.1:${port}/atlas/callback`);
            callback.searchParams.set('state', state);
            if (allow) {
                const { data } = await api.post('/v2/devices/approve', { challenge });
                callback.searchParams.set('code', data.code);
            }
            window.location.replace(callback.href);
        } catch {
            setError(true);
            setBusy(false);
        }
    }
    return <main className="min-h-screen flex items-center justify-center bg-background p-6 text-text-primary">
        <section className="notion-card max-w-md p-7 space-y-5">
            <Monitor className="text-primary" size={32} />
            <h1 className="text-2xl font-semibold">Connect KDE Desktop?</h1>
            <p>Continue as <strong>{user.email}</strong></p>
            <p className="text-sm text-text-secondary">The widget will have access to your Atlas account on this computer.
                Only allow this if you started sign-in from the Atlas panel. You can disconnect it in Settings.</p>
            {error && <p role="alert">Couldn’t approve the connection. Try again.</p>}
            <div className="flex gap-4">
                <button disabled={busy} onClick={() => finish(true)} className="bg-primary text-background rounded-lg px-5 py-2 font-semibold">Allow</button>
                <button disabled={busy} onClick={() => finish(false)}>Cancel</button>
            </div>
            <Link className="block text-sm text-primary" to="/profile">Manage connected devices</Link>
        </section>
    </main>;
}

export function Devices() {
    const { user } = useAuth();
    const devices = useQuery({ refetchInterval: 30000, queryKey: ['devices', user.id], queryFn: async () => (await api.get('/v2/devices')).data });
    const revoke = useMutation({
        mutationFn: id => api.delete('/v2/devices/' + id),
        onSuccess: () => devices.refetch(),
    });
    return <section className="notion-card p-6 space-y-4">
        <h2 className="text-lg font-semibold">Connected devices</h2>
        <p className="text-sm text-text-secondary">Disconnecting ends access. Saved records remain on the device.</p>
        {devices.isPending && <p>Loading devices…</p>}
        {devices.isError && <button onClick={() => devices.refetch()}>Retry loading devices</button>}
        {devices.data?.map(row => {
            const Icon = row.device === 'KDE Desktop' ? Monitor : row.device === 'Android' ? Smartphone : Globe;
            return <div key={row.id} className="flex items-center gap-3 border-t border-border-subtle pt-4">
                <Icon size={19} />
                <div className="flex-1 text-sm">{row.current ? 'This browser' : row.device}
                    <small className="block text-text-secondary">{row.connected ? new Date(row.connected).toLocaleString() : row.id.slice(0, 8)}</small>
                </div>
                {!row.current && <button className="text-primary text-sm" disabled={revoke.isPending}
                    onClick={() => { if (window.confirm(`Disconnect ${row.device}? You’ll need to sign in again there.`)) revoke.mutate(row.id); }}>Disconnect</button>}
            </div>;
        })}
        {revoke.isError && <p role="alert">Couldn’t disconnect this device. Try again.</p>}
    </section>;
}
