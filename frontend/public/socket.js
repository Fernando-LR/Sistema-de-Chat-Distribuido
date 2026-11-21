// Conexão WebSocket com autenticação, reconexão com backoff e verificação de vida (P4.T4).
// Protocolo (D-022/D-023): o cliente envia {type:"auth", token} ao conectar; o servidor
// responde {type:"ready", replica}. Depois vêm "message", "ack", "error", "sync" e "pong".
class ChatSocket {
  constructor({ getToken, onState, onEvent, onAuthFailed }) {
    this.getToken = getToken;
    this.onState = onState;
    this.onEvent = onEvent;
    this.onAuthFailed = onAuthFailed;
    this.ws = null;
    this.ready = false;
    this.attempt = 0;
    this.stopped = true;
    this.lastRx = 0;
    this.retryTimer = null;
    this.readyTimer = null;
    this.heartbeat = null;
  }

  start() {
    this.stopped = false;
    this.attempt = 0;
    this.open();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    clearTimeout(this.readyTimer);
    clearInterval(this.heartbeat);
    const ws = this.ws;
    this.ws = null;
    this.ready = false;
    if (ws) ws.close(1000);
    this.onState("offline", "");
  }

  open() {
    this.onState(this.attempt === 0 ? "connecting" : "reconnecting", "");
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    let ws;
    try {
      ws = new WebSocket(`${scheme}://${location.host}/ws`);
    } catch (_) {
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;
    this.ready = false;

    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: this.getToken() }));

    // Se o servidor aceitar a conexão mas nunca responder "ready", desiste e tenta de novo
    clearTimeout(this.readyTimer);
    this.readyTimer = setTimeout(() => {
      if (this.ws === ws && !this.ready) ws.close();
    }, 8000);

    ws.onmessage = (event) => {
      if (this.ws !== ws) return;
      this.lastRx = Date.now();
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      if (data.type === "pong") return;
      if (data.type === "ready") {
        clearTimeout(this.readyTimer);
        this.ready = true;
        this.attempt = 0;
        this.startHeartbeat();
        this.onState("online", data.replica || "");
      }
      this.onEvent(data);
    };

    ws.onclose = (event) => {
      if (this.ws !== ws) return; // conexão antiga, já substituída
      clearTimeout(this.readyTimer);
      clearInterval(this.heartbeat);
      this.ready = false;
      this.ws = null;
      if (this.stopped) return;
      if (event.code === 4401) {
        this.stopped = true;
        this.onState("offline", "");
        this.onAuthFailed();
        return;
      }
      this.scheduleReconnect();
    };

    ws.onerror = () => {
      /* o onclose vem em seguida e cuida da reconexão */
    };
  }

  // Backoff exponencial com sorteio (jitter): 0,25–0,5 s, 0,5–1 s, ... até 4–8 s
  scheduleReconnect() {
    this.onState("reconnecting", "");
    const base = Math.min(8000, 500 * 2 ** this.attempt);
    const delay = base / 2 + Math.random() * (base / 2);
    this.attempt += 1;
    clearTimeout(this.retryTimer);
    this.retryTimer = setTimeout(() => this.open(), delay);
  }

  // Detecta conexões "mortas" sem aviso (ex.: rede caiu): ping a cada 15 s; sem resposta por 40 s, reconecta
  startHeartbeat() {
    clearInterval(this.heartbeat);
    this.heartbeat = setInterval(() => {
      if (!this.ws) return;
      if (Date.now() - this.lastRx > 40000) {
        this.ws.close();
        return;
      }
      this.send({ type: "ping" });
    }, 15000);
  }

  send(payload) {
    if (!this.ready || !this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(payload));
    return true;
  }
}
