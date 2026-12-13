import axios from "axios";
const baseURL = import.meta.env.VITE_API_URL || "http://localhost:8000/api";
export const api = axios.create({ baseURL, paramsSerializer: { indexes: null } });
export const logout = () => { localStorage.clear(); location.assign("/login"); };
api.interceptors.request.use((c) => {
  const t = localStorage.getItem("access");
  if (t) c.headers.Authorization = `Bearer ${t}`;
  return c;
});
api.interceptors.response.use(null, async (err) => {
  const refresh = localStorage.getItem("refresh");
  if (err.response?.status === 401 && refresh && !err.config.retried) {
    try {
      const { data } = await axios.post(`${baseURL}/auth/refresh/`, { refresh });
      localStorage.setItem("access", data.access);
      return api({ ...err.config, retried: true });
    } catch { logout(); }
  }
  throw err;
});
export const errorText = (e) => e?.response?.data ? [e.response.data.detail].flat().map((d) => d?.msg ? `${d.loc.at(-1)}: ${d.msg}` : d).join(" ") : e?.message;
