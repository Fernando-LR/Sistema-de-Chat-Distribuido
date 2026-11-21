// Chat Distribuído: autenticação (P4.T2), conversas (P4.T3) e mensagens em tempo real (P4.T4).
const STORAGE_KEY = "chat.session";
const USERNAME_RE = /^[A-Za-z0-9_.-]{3,32}$/;
const PAGE = 50; // mensagens por página de histórico

// UUID v4 (crypto.randomUUID só existe em contextos seguros; getRandomValues funciona em qualquer um)
function uuid4() {
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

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
  let socket = null; // fora do estado reativo: o Alpine não deve embrulhar o WebSocket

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
    hasMore: false,
    loadingOlder: false,

    // Tempo real
    wsState: "offline", // offline | connecting | online | reconnecting
    replica: "",
    cursors: {}, // conversa -> último seq recebido sem lacunas (usado no sync)
    ahead: {}, // conversa -> seqs recebidos fora de ordem, acima do cursor
    unread: {},
    pending: [], // mensagens enviadas e ainda sem confirmação (ack)
    draft: "",
    listReloadTimer: null,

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
      if (this.session) {
        this.loadConversations();
        this.startSocket();
      }
    },

    get connLabel() {
      return { online: "Conectado", connecting: "Conectando…", reconnecting: "Reconectando…", offline: "Desconectado" }[this.wsState];
    },

    get activePending() {
      return this.pending.filter((p) => p.conversation_id === this.activeId);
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
        this.startSocket();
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
      clearTimeout(this.listReloadTimer);
      this.stopSocket();
      this.session = null;
      this.cursors = {};
      this.ahead = {};
      this.unread = {};
      this.pending = [];
      this.draft = "";
      this.hasMore = false;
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
        for (const c of result.data) {
          // conversa nova para este cliente: o histórico no banco é contíguo até o último seq
          if (this.cursors[c.id] === undefined) this.cursors[c.id] = c.last_message ? c.last_message.seq : 0;
        }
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
      this.hasMore = false;
      this.unread = { ...this.unread, [id]: 0 };
      this.loadingMessages = true;
      try {
        const result = await this.authed(`/api/conversations/${id}/messages?limit=${PAGE}`);
        if (this.activeId !== id) return; // o usuário já abriu outra conversa
        const history = result.ok ? result.data : [];
        // mensagens que chegaram ao vivo durante o carregamento não podem se perder
        this.messages = this.mergeMessages(history, this.messages);
        this.adoptHistory(id, history);
        this.hasMore = history.length === PAGE && history[0].seq > 1;
      } catch (e) {
        /* sessão expirada: o logout já cuidou da tela */
      } finally {
        if (this.activeId === id) this.loadingMessages = false;
      }
      this.scrollToEnd();
    },

    async loadOlder() {
      if (!this.messages.length || this.loadingOlder) return;
      const id = this.activeId;
      const first = this.messages[0].seq;
      this.loadingOlder = true;
      try {
        const result = await this.authed(`/api/conversations/${id}/messages?before_seq=${first}&limit=${PAGE}`);
        if (this.activeId !== id || !result.ok) return;
        const el = this.$refs.msgs;
        const previousHeight = el ? el.scrollHeight : 0;
        this.messages = this.mergeMessages(result.data, this.messages);
        this.hasMore = result.data.length === PAGE && result.data[0].seq > 1;
        this.$nextTick(() => {
          if (el) el.scrollTop = el.scrollHeight - previousHeight; // mantém a posição de leitura
        });
      } catch (e) {
        /* sessão expirada */
      } finally {
        this.loadingOlder = false;
      }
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

    nearBottom() {
      const el = this.$refs.msgs;
      return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 120;
    },

    // ---- Tempo real (WebSocket) ----
    startSocket() {
      this.stopSocket();
      socket = new ChatSocket({
        getToken: () => (this.session ? this.session.token : ""),
        onState: (state, replica) => {
          this.wsState = state;
          this.replica = state === "online" ? replica : "";
        },
        onEvent: (data) => this.handleEvent(data),
        onAuthFailed: () => this.logout("Não foi possível autenticar a conexão. Entre novamente."),
      });
      socket.start();
    },

    stopSocket() {
      if (socket) socket.stop();
      socket = null;
    },

    handleEvent(data) {
      switch (data.type) {
        case "ready":
          this.onReady();
          break;
        case "message":
          this.receiveMessage(data.message);
          break;
        case "ack":
          this.onAck(data);
          break;
        case "error":
          this.onServerError(data);
          break;
        case "sync":
          data.messages.forEach((m) => this.receiveMessage(m));
          if (data.truncated.length) this.requestSync(data.truncated); // ainda há mais: pede o resto
          break;
      }
    },

    // Ao (re)conectar: atualiza a lista, recupera o que foi perdido (sync) e reenvia o que estava pendente
    async onReady() {
      await this.loadConversations();
      this.requestSync();
      this.flushPending();
    },

    requestSync(only = null) {
      const ids = (only || this.conversations.map((c) => c.id)).filter((id) => this.cursors[id] !== undefined);
      for (let i = 0; i < ids.length; i += 100) {
        const cursors = {};
        ids.slice(i, i + 100).forEach((id) => (cursors[id] = this.cursors[id]));
        if (socket) socket.send({ type: "sync", cursors });
      }
    },

    // Registra um seq como recebido. Devolve false se já era conhecido (duplicata).
    // O cursor só avança sem lacunas: se o seq 6 chega antes do 5, o cursor espera o 5.
    markSeen(conv, seq) {
      const cursor = this.cursors[conv] ?? 0;
      const ahead = this.ahead[conv] || (this.ahead[conv] = []);
      if (seq <= cursor || ahead.includes(seq)) return false;
      if (seq !== cursor + 1) {
        ahead.push(seq);
        return true;
      }
      let next = seq;
      while (ahead.includes(next + 1)) next += 1;
      this.cursors[conv] = next;
      this.ahead[conv] = ahead.filter((s) => s > next);
      return true;
    },

    // O histórico vindo do banco é contíguo: tudo até o seq mais novo dele está resolvido
    adoptHistory(conv, history) {
      if (!history.length) return;
      const newest = history[history.length - 1].seq;
      if (newest > (this.cursors[conv] ?? 0)) {
        this.cursors[conv] = newest;
        this.ahead[conv] = (this.ahead[conv] || []).filter((s) => s > newest);
      }
    },

    mergeMessages(a, b) {
      const bySeq = new Map();
      [...a, ...b].forEach((m) => bySeq.set(m.seq, m));
      return [...bySeq.values()].sort((x, y) => x.seq - y.seq);
    },

    receiveMessage(m) {
      const conv = m.conversation_id;
      if (!this.conversations.some((c) => c.id === conv)) {
        this.scheduleListReload(); // conversa que este cliente ainda não conhecia
        return;
      }
      if (!this.markSeen(conv, m.seq)) return; // duplicata (ex.: o eco da própria mensagem)

      this.pending = this.pending.filter((p) => p.client_msg_id !== m.client_msg_id);
      this.conversations = this.conversations
        .map((c) => (c.id === conv && (!c.last_message || m.seq > c.last_message.seq) ? { ...c, last_message: m } : c))
        .sort((x, y) => this.activityOf(y).localeCompare(this.activityOf(x)));

      const mine = m.sender_id === this.session.userId;
      if (conv === this.activeId) {
        const follow = mine || this.nearBottom();
        this.messages = this.mergeMessages(this.messages, [m]);
        if (follow) this.scrollToEnd();
      } else if (!mine) {
        this.unread = { ...this.unread, [conv]: (this.unread[conv] || 0) + 1 };
      }
    },

    activityOf(c) {
      return c.last_message ? c.last_message.created_at : c.created_at;
    },

    scheduleListReload() {
      clearTimeout(this.listReloadTimer);
      this.listReloadTimer = setTimeout(() => this.loadConversations(), 300);
    },

    // ---- Envio ----
    sendMessage() {
      const body = this.draft.trim();
      if (!body || this.activeId === null) return;
      const pending = { client_msg_id: uuid4(), conversation_id: this.activeId, body, state: "sending", error: "" };
      this.pending = [...this.pending, pending];
      this.draft = "";
      this.transmit(pending);
      this.scrollToEnd();
    },

    // Mesmo client_msg_id em cada tentativa: o servidor garante que não duplica (idempotência)
    transmit(p) {
      if (socket) {
        socket.send({ type: "send", conversation_id: p.conversation_id, body: p.body, client_msg_id: p.client_msg_id });
      }
    },

    flushPending() {
      this.pending.filter((p) => p.state === "sending").forEach((p) => this.transmit(p));
    },

    onAck(data) {
      this.pending = this.pending.filter((p) => p.client_msg_id !== data.client_msg_id);
      this.receiveMessage(data.message);
    },

    onServerError(data) {
      const texts = {
        forbidden: "Você não participa desta conversa.",
        bad_request: "Mensagem inválida.",
        conflict: "Identificador de mensagem repetido.",
      };
      this.pending = this.pending.map((p) =>
        p.client_msg_id === data.client_msg_id ? { ...p, state: "failed", error: texts[data.code] || "Não foi possível enviar." } : p
      );
    },

    discard(p) {
      this.pending = this.pending.filter((x) => x.client_msg_id !== p.client_msg_id);
    },

    // ---- Apresentação ----
    initial(text) {
      return (text || "?").charAt(0).toUpperCase();
    },

    // Matiz estável por nome: cada conversa/usuário mantém a mesma cor de avatar.
    hue(text) {
      let h = 0;
      for (const ch of String(text || "")) h = (h * 31 + ch.charCodeAt(0)) % 360;
      return h;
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
