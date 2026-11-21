"""Distribuição entre réplicas via Redis Streams (D-009).

Fluxo: a réplica que recebeu a mensagem grava no PostgreSQL e publica no stream
(XADD). TODAS as réplicas, inclusive a que publicou, leem o stream (XREAD, sem
consumer group) e entregam aos seus próprios clientes conectados. O banco é a
fonte da verdade: o que o stream não entregar é recuperado pelo `seq` (P3.T3).
"""
import asyncio
import json
import logging

from .config import STREAM_KEY, STREAM_MAXLEN
from .hub import deliver_local

log = logging.getLogger("chat.events")

_client = None  # cliente redis.asyncio; definido no startup (None nos testes unitários)


def set_client(client) -> None:
    global _client
    _client = client


async def publish_message(message: dict, member_ids: list[int]) -> None:
    """Publica o evento no stream. Se o Redis falhar, entrega só às conexões desta
    réplica (melhor esforço); as outras réplicas recuperam pelo histórico."""
    if _client is not None:
        try:
            payload = json.dumps({"message": message, "member_ids": member_ids})
            await _client.xadd(
                STREAM_KEY, {"data": payload}, maxlen=STREAM_MAXLEN, approximate=True
            )
            return
        except Exception:
            log.exception("falha ao publicar no Redis; entregando apenas localmente")
    await deliver_local(message, member_ids)


async def _last_id(client) -> str:
    entries = await client.xrevrange(STREAM_KEY, count=1)
    return entries[0][0] if entries else "0-0"


def _iter_entries(response):
    """Aceita a resposta do XREAD nos dois formatos do redis-py (RESP2 e RESP3)."""
    if not response:
        return
    pairs = response.items() if isinstance(response, dict) else response
    for _stream, entries in pairs:
        yield from entries


async def consume(client, deliver=deliver_local, block_ms: int = 5000) -> None:
    """Lê o stream para sempre e entrega cada evento às conexões locais.
    Começa pelo fim do stream (só eventos novos) e se recupera sozinho se o Redis cair."""
    last_id = None
    backoff = 0.5
    while True:
        try:
            if last_id is None:
                last_id = await _last_id(client)
            response = await client.xread({STREAM_KEY: last_id}, count=100, block=block_ms)
            backoff = 0.5
            for entry_id, fields in _iter_entries(response):
                last_id = entry_id
                try:
                    event = json.loads(fields["data"])
                    await deliver(event["message"], event["member_ids"])
                except Exception:
                    log.exception("evento inválido ignorado: %s", entry_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("consumidor do Redis falhou (%r); nova tentativa em %.1fs", exc, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5)
