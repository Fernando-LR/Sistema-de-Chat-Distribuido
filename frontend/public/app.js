// Chat Distribuído: autenticação (P4.T2). A lista de conversas e o WebSocket entram em P4.T3/T4.
const STORAGE_KEY = "chat.session";
const USERNAME_RE = /^[A-Za-z0-9_.-]{3,32}$/;

// Lê as claims de um JWT (sem validar a assinatura: quem valida é o servidor)
function parseJwt(token) {
  const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  const padded = part + "=".repeat((4 - (part.length % 4)) % 4);
  const bytes = Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

// Chamada à API pela mesma origem (o HAProxy roteia /auth e /api)
async function api(path, { method = "GET", body, token } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  let data = null;
  try {
    data = await response.json();
  } catch (_) {
    /* resposta sem corpo JSON */
  }
  return { ok: response.ok, status: response.status, data };
}

document.addEventListener("alpine:init", () => {
  Alpine.data("chatApp", () => ({
    mode: "login",
    username: "",
    password: "",
    busy: false,
    error: "",
    notice: "",
    session: null, // { token, userId, username, exp }
    expiryTimer: null,

    init() {
      this.restoreSession();
    },

    get expiresAtLabel() {
      return this.session ? new Date(this.session.exp * 1000).toLocaleTimeString("pt-BR") : "";
    },

    setMode(mode) {
      this.mode = mode;
      this.error = "";
      this.notice = "";
    },

    validate() {
      if (!USERNAME_RE.test(this.username)) {
        return "O nome de usuário deve ter de 3 a 32 caracteres: letras, números, ponto, hífen ou sublinhado.";
      }
      if (this.mode === "register" && (this.password.length < 6 || this.password.length > 64)) {
        return "A senha deve ter de 6 a 64 caracteres.";
      }
      if (!this.password) return "Informe a senha.";
      return "";
    },

    async submit() {
      this.error = "";
      this.notice = "";
      const problem = this.validate();
      if (problem) {
        this.error = problem;
        return;
      }
      this.busy = true;
      try {
        const credentials = { username: this.username, password: this.password };
        if (this.mode === "register") {
          const created = await api("/auth/register", { method: "POST", body: credentials });
          if (created.status === 409) throw new Error("Esse nome de usuário já existe.");
          if (!created.ok) throw new Error("Não foi possível criar a conta. Confira os dados.");
        }
        const login = await api("/auth/login", { method: "POST", body: credentials });
        if (login.status === 401) throw new Error("Usuário ou senha inválidos.");
        if (!login.ok) throw new Error("Não foi possível entrar. Tente novamente.");
        this.startSession(login.data.access_token, login.data.user_id);
        this.password = "";
      } catch (e) {
        this.error = e instanceof TypeError ? "Sem conexão com o servidor. Tente novamente." : e.message;
      } finally {
        this.busy = false;
      }
    },

    startSession(token, userId) {
      const claims = parseJwt(token);
      this.session = { token, userId, username: claims.username, exp: claims.exp };
      try {
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify(this.session));
      } catch (_) {
        /* sem armazenamento: a sessão vale só até recarregar a página */
      }
      this.scheduleExpiry();
    },

    restoreSession() {
      try {
        const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "null");
        if (saved && saved.exp * 1000 > Date.now()) {
          this.session = saved;
          this.scheduleExpiry();
        } else if (saved) {
          this.logout("Sua sessão expirou. Entre novamente.");
        }
      } catch (_) {
        /* armazenamento indisponível ou corrompido */
      }
    },

    // O token expira em 60 min: ao chegar a hora, volta para a tela de entrada
    scheduleExpiry() {
      clearTimeout(this.expiryTimer);
      const ms = this.session.exp * 1000 - Date.now();
      this.expiryTimer = setTimeout(() => this.logout("Sua sessão expirou. Entre novamente."), Math.max(ms, 0));
    },

    logout(message = "") {
      clearTimeout(this.expiryTimer);
      this.session = null;
      this.mode = "login";
      this.notice = message;
      try {
        sessionStorage.removeItem(STORAGE_KEY);
      } catch (_) {
        /* ignorar */
      }
    },
  }));
});
