"""Distribuição entre réplicas via Redis Streams (RF-07), com Redis falso em memória.
Cada "réplica" é um consumidor com o seu próprio registro de mensagens entregues."""
import asyncio

import fakeredis
import pytest

from app import events

MSG = {"conversation_id": 1, "seq": 1, "body": "oi"}


def run(coro):
    return asyncio.run(coro)


class Replica:
    """Consumidor que guarda o que entregaria aos clientes locais."""

    def __init__(self, server):
        self.client = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
        self.delivered = []
        self.task = None

    async def deliver(self, message, member_ids):
        self.delivered.append((message["seq"], member_ids))

    async def start(self):
        self.task = asyncio.create_task(events.consume(self.client, self.deliver, block_ms=100))
        await asyncio.sleep(0.1)  # deixa o consumidor ler o fim do stream

    async def stop(self):
        self.task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await self.task


async def wait_for(predicate, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if predicate():
            return True
        await asyncio.sleep(0.02)
    return False


def test_evento_publicado_chega_a_todas_as_replicas():
    async def scenario():
        server = fakeredis.FakeServer()
        r1, r2 = Replica(server), Replica(server)
        await r1.start()
        await r2.start()
        events.set_client(r1.client)  # a mensagem entrou pela réplica 1
        try:
            await events.publish_message({**MSG, "seq": 1}, [1, 2])
            await events.publish_message({**MSG, "seq": 2}, [1, 2])
            assert await wait_for(lambda: len(r1.delivered) == 2 and len(r2.delivered) == 2)
            assert r1.delivered == r2.delivered == [(1, [1, 2]), (2, [1, 2])]
        finally:
            events.set_client(None)
            await r1.stop()
            await r2.stop()

    run(scenario())


def test_consumidor_novo_nao_recebe_eventos_antigos():
    async def scenario():
        server = fakeredis.FakeServer()
        publisher = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
        events.set_client(publisher)
        try:
            await events.publish_message({**MSG, "seq": 1}, [1])
            late = Replica(server)
            await late.start()
            await events.publish_message({**MSG, "seq": 2}, [1])
            assert await wait_for(lambda: len(late.delivered) == 1)
            assert late.delivered == [(2, [1])]
            await late.stop()
        finally:
            events.set_client(None)

    run(scenario())


def test_evento_invalido_e_ignorado_e_o_consumo_continua():
    async def scenario():
        server = fakeredis.FakeServer()
        replica = Replica(server)
        await replica.start()
        events.set_client(replica.client)
        try:
            await replica.client.xadd(events.STREAM_KEY, {"data": "isto não é json"})
            await events.publish_message({**MSG, "seq": 7}, [1])
            assert await wait_for(lambda: replica.delivered == [(7, [1])])
        finally:
            events.set_client(None)
            await replica.stop()

    run(scenario())


def test_falha_do_redis_na_publicacao_entrega_so_localmente(monkeypatch):
    class BrokenRedis:
        async def xadd(self, *args, **kwargs):
            raise ConnectionError("redis fora do ar")

    local = []

    async def fake_local(message, member_ids):
        local.append(message["seq"])

    monkeypatch.setattr(events, "deliver_local", fake_local)
    events.set_client(BrokenRedis())
    try:
        run(events.publish_message({**MSG, "seq": 5}, [1]))
    finally:
        events.set_client(None)
    assert local == [5]


def test_sem_redis_configurado_entrega_localmente(monkeypatch):
    local = []

    async def fake_local(message, member_ids):
        local.append(message["seq"])

    monkeypatch.setattr(events, "deliver_local", fake_local)
    events.set_client(None)
    run(events.publish_message({**MSG, "seq": 9}, [1]))
    assert local == [9]
