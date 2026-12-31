import asyncio
import json
from types import SimpleNamespace
import pytest
import bot
import config
import core
import events
import schema
import state

@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    state.reset_world()
    monkeypatch.setattr(events,"LOGGING",False)
    monkeypatch.setattr(state,"STATE_FILE",str(tmp_path/"world.json"))
    monkeypatch.setattr(state,"REQUIRE_STATE",True)
    monkeypatch.setattr(core,"POSTING_ENABLED",False)
    monkeypatch.setattr(core,"_llm_retry_at",0)
    core.pause_event.set()
    yield
    core.pause_event.set()

def test_required_state_fail_closed(tmp_path):
    with pytest.raises(RuntimeError):state.load_state()
    f=tmp_path/"world.json"
    f.write_text("{corrupt",encoding="utf-8")
    with pytest.raises(RuntimeError):state.load_state()
    assert f.read_text()=="{corrupt"

def test_restore_live_colony_clears_extinction_preserves_manual_pause(tmp_path):
    ws=state.world_state
    ws["tick"]=360
    ws["extinct"]=True
    ws["manually_paused"]=True
    ws["graveyard"]=[{"id":"pawn_14","name":"Earlier resident"}]
    state.save_state()
    assert not list(tmp_path.glob(".terrarium-state-*"))
    state.load_state()
    assert ws["tick"]==360 and len(ws["pawns"])==2 and len(ws["graveyard"])==1
    assert not ws["extinct"] and ws["manually_paused"]
    assert state.next_pawn_id()=="pawn_15"

def test_only_configured_server_admin_can_manage(monkeypatch):
    monkeypatch.setattr(config,"TERRARIUM_GUILD_ID","999")
    def ctx(guild=999,user=11,admin=False,manage=False,bot_user=False):
        return SimpleNamespace(guild=SimpleNamespace(id=guild,owner_id=10),channel=SimpleNamespace(name="terra"),
            author=SimpleNamespace(id=user,bot=bot_user,guild_permissions=SimpleNamespace(administrator=admin,manage_guild=manage)))
    assert not bot._is_world_admin(ctx())
    assert bot._is_world_admin(ctx(admin=True))
    assert bot._is_world_admin(ctx(manage=True))
    assert not bot._is_world_admin(ctx(guild=777,admin=True))
    assert not bot._is_world_admin(ctx(bot_user=True,admin=True))
    assert not bot._is_world_admin(ctx(admin=True),owner_only=True)
    assert bot._is_world_admin(ctx(user=10),owner_only=True)

def test_fallback_is_valid_and_advances_two_ticks_without_repeated_api(monkeypatch):
    state.world_state["tick"]=360
    calls=[]
    def failed(*args,**kwargs):
        calls.append(1)
        raise RuntimeError("model unavailable")
    monkeypatch.setattr(core,"_llm_call",failed)
    snapshots=[]
    async def broadcast(snapshot=None):
        snapshots.append(snapshot)
    monkeypatch.setattr(core.feed,"broadcast",broadcast)
    # No external services in this test, including lore generation.
    async def nothing(*a,**kw): return None
    for name in ("_chronicle_season","_inscribe_monument","_eulogize_fallen","_notify_adopted","_run_architect","_run_council"):
        monkeypatch.setattr(core,name,nothing)
    monkeypatch.setattr(core,"post_to_discord",lambda *a,**k:None)
    monkeypatch.setattr(core,"post_crisis",lambda *a,**k:None)
    schema.build_models().model_validate(core._fallback_payload())
    asyncio.run(core.run_tick())
    asyncio.run(core.run_tick())
    assert len(calls)==1
    assert state.world_state["tick"]==362 and [s["tick"] for s in snapshots]==[361,362]
    assert json.loads(open(state.STATE_FILE).read())["tick"]==362

def test_add_after_extinction_resumes_unless_manually_paused(monkeypatch):
    class Context:
        async def send(self,*a,**kw):pass
    async def run():
        state.world_state["extinct"]=True
        state.world_state["pawns"]={}
        core.pause_event.clear()
        await bot.add_pawn.callback(Context(),name="Willow")
        assert not state.world_state["extinct"] and core.pause_event.is_set()
        state.world_state["extinct"]=True
        state.world_state["pawns"]={}
        state.world_state["manually_paused"]=True
        core.pause_event.clear()
        await bot.add_pawn.callback(Context(),name="Hazel")
        assert not state.world_state["extinct"] and not core.pause_event.is_set()
    asyncio.run(run())
