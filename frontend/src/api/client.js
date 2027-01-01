import axios from 'axios';

let rawBaseUrl = import.meta.env.VITE_API_URL || 'http://localhost:8000';

// Auto-prefix https if protocol is missing and it's not localhost
if (rawBaseUrl && !rawBaseUrl.startsWith('http') && !rawBaseUrl.includes('localhost')) {
    rawBaseUrl = `https://${rawBaseUrl}`;
}

const baseURL = rawBaseUrl.endsWith('/') ? rawBaseUrl.slice(0, -1) : rawBaseUrl;

const api = axios.create({
    baseURL,
});

api.interceptors.request.use((config) => {
    const token = localStorage.getItem('access_token') || sessionStorage.getItem('access_token');
    if (token) {
        config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
});

export function clearSession() {
    for (const storage of [sessionStorage, localStorage]) {
        storage.removeItem('access_token');
        storage.removeItem('refresh_token');
    }
}

let refreshing;
async function rotate(storage, token) {
    try {
        const { data } = await axios.post(`${baseURL}/auth/refresh`, { refresh_token: token });
        if (storage.getItem('refresh_token') !== token) return;
        storage.setItem('access_token', data.access_token);
        storage.setItem('refresh_token', data.refresh_token);
    } catch (error) {
        if (error.response?.status === 401 && storage.getItem('refresh_token') === token) {
            clearSession();
            if (window.location.pathname === '/connect/kde') window.location.reload();
            else window.location.assign('/login');
        }
        throw error;
    }
}

api.interceptors.response.use(response => response, async error => {
    const request = error.config;
    if (error.response?.status !== 401 || request._retry || request.url.startsWith('/auth/')) throw error;
    const storage = localStorage.getItem('refresh_token') ? localStorage : sessionStorage;
    const token = storage.getItem('refresh_token');
    if (!token) throw error;
    request._retry = true;
    if (request.headers.Authorization === `Bearer ${storage.getItem('access_token')}`) {
        refreshing ??= rotate(storage, token).finally(() => { refreshing = undefined; });
        await refreshing;
    }
    if (!storage.getItem('access_token')) throw error;
    return api(request);
});

export { baseURL };
export default api;
