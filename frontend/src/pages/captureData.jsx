import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../context/AuthContext';
import api from '../api/client';

export function useRead(path, params, options = {}) {
    const { user } = useAuth();
    return useQuery({
        queryKey: ['capture', user.id, path, params],
        queryFn: async ({ signal }) => (await api.get('/v2/' + path, { params, signal })).data,
        retry: 1, refetchInterval: 60000, ...options,
    });
}

export function useWrite() {
    const cache = useQueryClient();
    return useMutation({
        mutationFn: ({ path, data, method = 'post' }) => api({ method, url: '/v2/' + path, data }),
        retry: (attempt, error) => attempt < 1 && (!error.response || error.response.status >= 500),
        onSettled: () => cache.invalidateQueries({ queryKey: ['capture'] }),
    });
}

export function Read({ query, children }) {
    if (query.isError) return <p role="alert">Couldn’t load records. <button onClick={() => query.refetch()}>Retry</button></p>;
    if (query.isPending) return <p role="status">Loading…</p>;
    return children(query.data);
}

export function WriteError({ action, onSuccess }) {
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
