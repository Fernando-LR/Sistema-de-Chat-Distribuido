// Chat Distribuído: autenticação (P4.T2) e conversas (P4.T3). O envio por WebSocket entra na P4.T4.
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

    // Conversas
    conversations: [],
    loadingConvs: false,
    listError: "",
    activeId: null,
    messages: [],
    loadingMessages: false,
    view: "list", // no celular: "list" ou "chat"

    // Nova conversa
    newOpen: false,
    newTab: "direct",
    searchQ: "",
    searchResults: [],
    searching: false,
    groupName: "",
    groupMembers: [],
    creating: false,
    newError: "",

    init() {
      this.restoreSession();
      if (this.session) this.loadConversations();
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
        this.loadConversations();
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
      this.conversations = [];
      this.activeId = null;
      this.messages = [];
      this.newOpen = false;
      this.view = "list";
      this.mode = "login";
      this.notice = message;
      try {
        sessionStorage.removeItem(STORAGE_KEY);
      } catch (_) {
        /* ignorar */
      }
    },

    // ---- Chamadas autenticadas ----
    async authed(path, options = {}) {
      const result = await api(path, { ...options, token: this.session.token });
      if (result.status === 401) {
        this.logout("Sua sessão expirou. Entre novamente.");
        throw new Error("sessão expirada");
      }
      return result;
    },

    // ---- Lista de conversas ----
    async loadConversations() {
      this.loadingConvs = true;
      this.listError = "";
      try {
        const result = await this.authed("/api/conversations");
        if (!result.ok) throw new Error();
        this.conversations = result.data;
      } catch (e) {
        if (this.session) this.listError = "Não foi possível carregar as conversas.";
      } finally {
        this.loadingConvs = false;
      }
    },

    get activeConv() {
      return this.conversations.find((c) => c.id === this.activeId) || null;
    },

    async openConversation(id) {
      this.activeId = id;
      this.view = "chat";
      this.messages = [];
      this.loadingMessages = true;
      try {
        const result = await this.authed(`/api/conversations/${id}/messages?limit=100`);
        if (this.activeId !== id) return; // o usuário já abriu outra conversa
        this.messages = result.ok ? result.data : [];
      } catch (e) {
        /* sessão expirada: o logout já cuidou da tela */
      } finally {
        if (this.activeId === id) this.loadingMessages = false;
      }
      this.scrollToEnd();
    },

    backToList() {
      this.view = "list";
    },

    scrollToEnd() {
      this.$nextTick(() => {
        const el = this.$refs.msgs;
        if (el) el.scrollTop = el.scrollHeight;
      });
    },

    // ---- Apresentação ----
    initial(text) {
      return (text || "?").charAt(0).toUpperCase();
    },

    preview(c) {
      const last = c.last_message;
      if (!last) return "Sem mensagens";
      if (last.sender_id === this.session.userId) return `Você: ${last.body}`;
      return c.type === "group" ? `${last.sender_username}: ${last.body}` : last.body;
    },

    membersLabel(c) {
      return c.type === "group" ? c.members.map((m) => m.username).join(", ") : "Conversa 1:1";
    },

    timeLabel(iso, forceClock = false) {
      const d = new Date(iso);
      const sameDay = d.toDateString() === new Date().toDateString();
      if (sameDay || forceClock) return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
      return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
    },

    // ---- Nova conversa (1:1 ou grupo) ----
    openNew() {
      this.newOpen = true;
      this.newTab = "direct";
      this.searchQ = "";
      this.searchResults = [];
      this.groupName = "";
      this.groupMembers = [];
      this.newError = "";
      this.$nextTick(() => document.getElementById("user-search")?.focus());
    },

    setNewTab(tab) {
      this.newTab = tab;
      this.newError = "";
    },

    async searchUsers() {
      const q = this.searchQ;
      if (!q) {
        this.searchResults = [];
        return;
      }
      this.searching = true;
      try {
        const result = await this.authed(`/auth/users?q=${encodeURIComponent(q)}`);
        if (q === this.searchQ) this.searchResults = result.ok ? result.data : [];
      } catch (e) {
        /* sessão expirada */
      } finally {
        this.searching = false;
      }
    },

    isMember(u) {
      return this.groupMembers.some((m) => m.id === u.id);
    },

    toggleMember(u) {
      this.groupMembers = this.isMember(u) ? this.groupMembers.filter((m) => m.id !== u.id) : [...this.groupMembers, u];
    },

    pickUser(u) {
      if (this.newTab === "group") this.toggleMember(u);
      else this.createDirect(u);
    },

    async createDirect(u) {
      this.creating = true;
      this.newError = "";
      try {
        const result = await this.authed("/api/conversations/direct", { method: "POST", body: { user_id: u.id } });
        if (!result.ok) throw new Error("Não foi possível iniciar a conversa.");
        await this.finishCreate(result.data.id);
      } catch (e) {
        if (this.session) this.newError = e.message;
      } finally {
        this.creating = false;
      }
    },

    async createGroup() {
      this.newError = "";
      if (!this.groupName) {
        this.newError = "Dê um nome ao grupo.";
        return;
      }
      if (this.groupMembers.length === 0) {
        this.newError = "Adicione pelo menos um participante.";
        return;
      }
      this.creating = true;
      try {
        const result = await this.authed("/api/conversations/group", {
          method: "POST",
          body: { name: this.groupName, member_ids: this.groupMembers.map((m) => m.id) },
        });
        if (!result.ok) throw new Error("Não foi possível criar o grupo.");
        await this.finishCreate(result.data.id);
      } catch (e) {
        if (this.session) this.newError = e.message;
      } finally {
        this.creating = false;
      }
    },

    async finishCreate(conversationId) {
      this.newOpen = false;
      await this.loadConversations();
      await this.openConversation(conversationId);
    },
  }));
});
