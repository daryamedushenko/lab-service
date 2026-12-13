import { useState } from "react";
import { Routes, Route, Link, Navigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, logout, errorText } from "./api";

const FORMATS = { onsite: "Очно", hybrid: "Гибрид", remote: "Удалённо" };
const STATUS = { draft: "Черновик", pending: "На модерации", published: "Опубликована", closed: "Закрыта",
  new: "Новая", review: "На рассмотрении", accepted: "Принята", rejected: "Отклонена" };
const useGet = (url, params, enabled = true) =>
  useQuery({ queryKey: [url, params], queryFn: async () => (await api.get(url, { params })).data, enabled });
function useSend(done) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: ([method, url, data]) => api({ method, url, data }),
    onSuccess: () => { qc.invalidateQueries(); done?.(); } });
}
const Err = ({ e }) => e ? <p role="alert" className="text-red-700">{errorText(e)}</p> : null;
const Field = ({ label, children }) => <label className="block"><span className="text-sm">{label}</span>{children}</label>;
function Direction(props) {
  const { data = [] } = useGet("/skills/");
  return <select {...props}><option value="">Направление</option>
    {data.filter((s) => s.kind === "direction").map((s) => <option key={s.id}>{s.name}</option>)}</select>;
}
async function download(url) {
  const { data } = await api.get(url, { responseType: "blob" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = url.split("/").pop();
  a.click();
}
function Admin() {
  const send = useSend();
  return <div className="form"><h1>Отчёты и импорт</h1>
    {["xlsx", "csv", "pdf"].map((f) => <button key={f} onClick={() => download(`/reports.${f}`)}>Отчёт {f}</button>)}
    <Field label="Справочник CSV: название, тип (skill, tag, direction)"><input type="file" accept=".csv" onChange={(e) => {
      const form = new FormData();
      form.append("file", e.target.files[0]);
      send.mutate(["post", "/skills/import/", form]);
    }} /></Field>
    {send.isSuccess && <p>Добавлено: {send.data.data.added}</p>}<Err e={send.error} />
    <p>Модерация и блокировка выполняются в панели /admin на сервере.</p></div>;
}
const Formats = (props) => <select {...props}><option value="">Любой формат</option>
  {Object.entries(FORMATS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>;

function Skills({ value, onChange, kinds = ["skill", "tag"] }) {
  const all = useGet("/skills/").data || [];
  const data = all.filter((s) => kinds.includes(s.kind));
  return <div className="flex flex-wrap gap-3">{data.map((s) => <label key={s.id} className="text-sm">
    <input type="checkbox" checked={value.includes(s.id)}
      onChange={(e) => onChange(e.target.checked ? [...value, s.id] : value.filter((i) => i !== s.id))} /> {s.name}</label>)}</div>;
}

function Catalog({ me }) {
  const [f, setF] = useState({ search: "", direction: "", work_format: "", skills: [], page: 1 });
  const { data = [], isLoading, error } = useGet("/vacancies/", f);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value, page: 1 });
  return <><h1>Открытые позиции в лабораториях</h1>
    <div className="card">
      <div className="grid gap-3 sm:grid-cols-3">
        <input placeholder="Поиск" value={f.search} onChange={set("search")} />
        <Direction value={f.direction} onChange={set("direction")} />
        <Formats value={f.work_format} onChange={set("work_format")} />
      </div>
      <Skills value={f.skills} onChange={(skills) => setF({ ...f, skills, page: 1 })} />
    </div>
    <Err e={error} />
    {!isLoading && !data.length && <p>Ничего не найдено. Измените фильтры.</p>}
    {data.map((v) => <Vacancy key={v.id} v={v} me={me} />)}
    <div className="flex gap-2"><button disabled={f.page === 1} onClick={() => setF({ ...f, page: f.page - 1 })}>Назад</button>
      <button disabled={data.length < 20} onClick={() => setF({ ...f, page: f.page + 1 })}>Дальше</button></div></>;
}

function Vacancy({ v, me }) {
  const [letter, setLetter] = useState("");
  const send = useSend();
  return <article className="card">
    <h2>{v.title}</h2>
    <p className="text-sm text-slate-600">{v.lab_name}, {v.direction}, {FORMATS[v.work_format]}</p>
    <p className="whitespace-pre-line">{v.description}</p>
    {me?.role === "student" && (send.isSuccess ? <p>Отклик отправлен</p> : <>
      <textarea maxLength={3000} placeholder="Сопроводительное письмо" value={letter} onChange={(e) => setLetter(e.target.value)} />
      <button disabled={send.isPending} onClick={() => send.mutate(["post", "/applications/", { vacancy: v.id, cover_letter: letter }])}>
        {send.isPending ? "Отправляем…" : "Откликнуться"}</button></>)}
    <Err e={send.error} />
  </article>;
}

function Auth() {
  const [reg, setReg] = useState(false);
  const [f, setF] = useState({ email: "", password: "", full_name: "", role: "student", consent: false });
  const [error, setError] = useState();
  const submit = async (e) => {
    e.preventDefault();
    try {
      if (reg) await api.post("/auth/register/", f);
      const { data } = await api.post("/auth/token/", f);
      localStorage.setItem("access", data.access);
      localStorage.setItem("refresh", data.refresh);
      location.assign("/profile");
    } catch (x) { setError(x); }
  };
  return <form onSubmit={submit} className="form"><h1>{reg ? "Регистрация" : "Вход"}</h1>
    <input type="email" required placeholder="Email" onChange={(e) => setF({ ...f, email: e.target.value })} />
    <input type="password" required placeholder="Пароль (от 8 символов)" onChange={(e) => setF({ ...f, password: e.target.value })} />
    {reg && <>
      <input required placeholder="ФИО" maxLength={150} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
      <input type="password" required placeholder="Повторите пароль" pattern={f.password.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} title="Пароли должны совпадать" />
      <select onChange={(e) => setF({ ...f, role: e.target.value })}>
        <option value="student">Я студент или исследователь</option><option value="lab">Я представляю лабораторию</option></select>
      <label className="block"><input type="checkbox" onChange={(e) => setF({ ...f, consent: e.target.checked })} /> Согласен на обработку персональных данных</label></>}
    <Err e={error} />
    <button>{reg ? "Зарегистрироваться" : "Войти"}</button>{" "}
    <button type="button" onClick={() => setReg(!reg)}>{reg ? "У меня есть аккаунт" : "Создать аккаунт"}</button>
  </form>;
}

const STUDENT = [["full_name", "Имя и фамилия"], ["direction", "Направление подготовки"], ["experience", "Опыт", "area"], ["resume_url", "Ссылка на резюме"], ["github_url", "GitHub"], ["scholar_url", "Google Scholar"]];
const LAB = [["name", "Название лаборатории"], ["description", "Описание", "area"], ["directions", "Направления"], ["contact_email", "Контактный email"], ["website", "Сайт"]];

function Inputs({ fields, f, setF }) {
  return fields.map(([k, label, type]) => <Field key={k} label={label}>
    {type === "area" ? <textarea value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
      : <input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}</Field>);
}

function Profile({ me }) {
  const { data } = useGet("/profile/");
  return data ? <ProfileForm me={me} initial={data} /> : null;
}
function ProfileForm({ me, initial }) {
  const [f, setF] = useState(initial);
  const send = useSend();
  const student = me.role === "student";
  return <div className="form"><h1>Профиль</h1>
    <Inputs fields={student ? STUDENT : LAB} f={f} setF={setF} />
    {student && <><Field label="Предпочитаемый формат"><Formats value={f.preferred_format} onChange={(e) => setF({ ...f, preferred_format: e.target.value })} /></Field>
      <p>Навыки и области интересов</p><Skills kinds={["skill", "direction"]} value={f.skills} onChange={(skills) => setF({ ...f, skills })} /></>}
    <button onClick={() => send.mutate(["patch", "/profile/", student ? f : { ...f, contact_email: f.contact_email || null }])}>Сохранить</button>
    {send.isSuccess && <p>Сохранено</p>}<Err e={send.error} />
  </div>;
}

const EMPTY = { title: "", direction: "", description: "", work_format: "onsite", places: 1, deadline: null, skills: [] };
function Dashboard() {
  const { data = [] } = useGet("/vacancies/", { mine: 1 });
  const [f, setF] = useState(EMPTY);
  const [open, setOpen] = useState();
  const save = useSend(() => setF(EMPTY));
  const move = useSend();
  return <><h1>Мои вакансии</h1>
    <div className="card">
      <h2>{f.id ? "Редактирование вакансии" : "Новая вакансия"}</h2>
      <Inputs fields={[["title", "Название"], ["description", "Описание", "area"]]} f={f} setF={setF} />
      <Direction value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value })} />
      <Formats value={f.work_format} onChange={(e) => setF({ ...f, work_format: e.target.value })} />
      <Field label="Количество мест"><input type="number" min="1" max="50" value={f.places} onChange={(e) => setF({ ...f, places: e.target.value })} /></Field>
      <Field label="Срок приёма"><input type="date" value={f.deadline || ""} onChange={(e) => setF({ ...f, deadline: e.target.value || null })} /></Field>
      <Skills value={f.skills} onChange={(skills) => setF({ ...f, skills })} />
      <button onClick={() => save.mutate(f.id ? ["patch", `/vacancies/${f.id}/`, f] : ["post", "/vacancies/", f])}>Сохранить вакансию</button>
      <Err e={save.error || move.error} />
    </div>
    {data.map((v) => <div key={v.id} className="card">
      <h2>{v.title}</h2><p>{STATUS[v.status]} {v.status === "draft" && v.reject_reason}</p>
      <div className="flex flex-wrap gap-2">
        <button onClick={() => setF(v)}>Изменить</button>
        {v.status === "draft" && <button onClick={() => move.mutate(["post", `/vacancies/${v.id}/submit/`])}>Отправить на модерацию</button>}
        {v.status === "published" && <button onClick={() => move.mutate(["post", `/vacancies/${v.id}/close/`])}>Закрыть</button>}
        <button onClick={() => setOpen(open === v.id ? null : v.id)}>Отклики</button>
        {["xlsx", "csv", "pdf"].map((x) => <button key={x} onClick={() => download(`/vacancies/${v.id}/applications.${x}`)}>{x}</button>)}
        <button onClick={() => confirm("Удалить вакансию?") && move.mutate(["post", `/vacancies/${v.id}/delete/`])}>Удалить</button>
      </div>
      {open === v.id && <Applications me={{ role: "lab" }} vacancy={v.id} />}
    </div>)}</>;
}

function Applications({ me, vacancy }) {
  const { data = [] } = useGet("/applications/", vacancy ? { vacancy } : {});
  const send = useSend();
  const lab = me.role === "lab";
  return <div>{!lab && <h1>Мои отклики</h1>}{!data.length && <p>Откликов пока нет.</p>}
    <Err e={send.error} />
    {data.map((a) => <div key={a.id} className="card">
      <h2>{lab ? a.profile.full_name || a.profile.email : a.vacancy_title}</h2>
      <p>{STATUS[a.status]}</p>
      {lab && <>
        <div className="flex items-center gap-3"><meter className="h-4 flex-1" min="0" max="100" value={a.match_score} /><b className="text-2xl">{a.match_score}%</b></div>
        <p>{a.ai_summary || "AI-резюме пока нет"}</p>
        <p className="text-sm">{a.profile.email}. {a.profile.experience}</p>
        {[a.profile.resume_url, a.profile.github_url, a.profile.scholar_url].filter(Boolean).map((u) =>
          <a key={u} href={u} target="_blank" rel="noreferrer" className="block underline">{u}</a>)}
      </>}
      <p className="whitespace-pre-line">{a.cover_letter}</p>
      {lab && <div className="flex flex-wrap gap-2">
        {["review", "accepted", "rejected"].map((s) => <button key={s} disabled={a.status === s}
          onClick={() => send.mutate(["post", `/applications/${a.id}/status/`, { status: s }])}>{STATUS[s]}</button>)}
        <button disabled={send.isPending} onClick={() => send.mutate(["post", `/applications/${a.id}/rescore/`])}>Пересчитать оценку</button>
      </div>}
    </div>)}</div>;
}

export default function App() {
  const logged = !!localStorage.getItem("access");
  const { data: me, isLoading } = useGet("/me/", undefined, logged);
  if (isLoading) return <p className="p-6">Загрузка…</p>;
  const only = (role, el) => me?.role === role ? el : <Navigate to="/login" />;
  return <div className="mx-auto max-w-4xl p-4">
    <nav className="mb-6 flex flex-wrap gap-5 font-semibold">
      <Link to="/">Каталог</Link>
      {me?.role === "student" && <Link to="/applications">Мои отклики</Link>}
      {me?.role === "admin" && <Link to="/reports">Отчёты</Link>}
      {me?.role === "lab" && <Link to="/dashboard">Дашборд</Link>}
      {me ? <><Link to="/profile">Профиль</Link><a href="#" onClick={logout}>Выйти</a></> : <Link to="/login">Войти</Link>}
    </nav>
    <Routes>
      <Route path="/" element={<Catalog me={me} />} />
      <Route path="/login" element={<Auth />} />
      <Route path="/profile" element={me && me.role !== "admin" ? <Profile me={me} /> : <Navigate to="/login" />} />
      <Route path="/reports" element={only("admin", <Admin />)} />
      <Route path="/applications" element={only("student", <Applications me={me} />)} />
      <Route path="/dashboard" element={only("lab", <Dashboard />)} />
    </Routes>
  </div>;
}
