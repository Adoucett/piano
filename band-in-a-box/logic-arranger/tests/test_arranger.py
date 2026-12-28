import hashlib, json, os, sys
import pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); os.chdir(ROOT)
from arranger import logicproj as P, take as K, harmony as H
from arranger.band import Band, report
SONG = json.load(open('songs/the-vigilante/song.json'))
pytestmark = pytest.mark.skipif(not os.path.exists(SONG['project']), reason='example project not on this machine')
@pytest.fixture(scope='module')
def proj(): return P.read(SONG['project'])
@pytest.fixture(scope='module')
def built(proj):
    ck = K.Clock(proj[1]); lead, log = K.clean(P.find(proj[0], SONG['lead']).notes, ck, 113 * 3840); return lead, log, Band(SONG, lead, ck).play()
def test_reads_known_project(proj):
    parts, tempo = proj; n = {p.name: len(p.notes) for p in parts}
    assert n['Piano'] == 1960 and n['Upright Bass'] == 421 and n['Brush Drums'] == 1158 and n['Concert Grand'] == 1277
    p = P.find(parts, 'Concert Grand'); assert P.find(parts, 'Upright Bass').transpose == 12 and P.find(parts, 'Piano').start == 0; assert p.start == 3840 and len(p.pedal) == 882; assert abs(tempo[0][1] - 134.71) < .01 and len(tempo) > 400
def test_cleaning_keeps_the_feel(proj, built):
    raw = P.find(proj[0], SONG['lead']).notes; lead, log, _ = built
    assert len(raw) * .95 < len(lead) <= len(raw) and abs(K.swing(raw) - K.swing(lead)) < .01
def test_band_stays_out_of_the_way(built):
    lead, _, out = built; r = report(lead, out); assert r['doubled'] == 0 and r['above_lead'] == 0 and r['grinds'] <= 6 and r['bass_rubs'] <= 25
    assert all(28 <= n[2] < 50 for n in out['bass']) and all(v for v in out.values())
def test_same_seed_same_music(proj, built):
    assert Band(SONG, built[0], K.Clock(proj[1])).play() == built[2]
def test_writes_a_copy_and_never_the_source(tmp_path, built):
    f = P.data_path(SONG['project']); h = lambda: hashlib.sha256(open(f, 'rb').read()).hexdigest(); a = h(); dst = str(tmp_path / 'x.logicx'); lead, _, out = built
    P.write(SONG['project'], dst, {SONG['lead']: lead, 'Piano': out['left_hand'], 'Upright Bass': out['bass'], 'Brush Drums': out['drums']}, [SONG['lead']])
    assert h() == a; q = P.find(P.read(dst)[0], SONG['lead']); assert len(q.pedal) == 882 and q.notes == sorted(lead) and not P.find(P.read(dst)[0], 'Piano').pedal
    with pytest.raises(SystemExit): P.write(SONG['project'], dst, {'Piano': out['left_hand']})
def test_chords():
    assert H.chord('Bm11/D') == (11, 2, 'm11'); assert H.misfit([[0, 960, 67, 90]], H.chord('A7'), 0, 1920) == 0; assert H.misfit([[0, 960, 68, 90]], H.chord('A7'), 0, 1920) > .9
def test_command_line_end_to_end(tmp_path, monkeypatch, capsys):
    from arranger.__main__ import main
    f = tmp_path / 'song.json'; f.write_text(json.dumps(dict(SONG, save_as=str(tmp_path / 'new.logicx'), edits=os.path.abspath('songs/the-vigilante/edits.txt')))); monkeypatch.setattr(sys, 'argv', ['arranger', 'arrange', str(f)]); main()
    assert 'wrote' in capsys.readouterr().out and len(P.read(str(tmp_path / 'new.logicx'))[0]) == 5
def test_polish_tightens_but_keeps_the_feel(proj):
    from arranger import polish as Q
    ck = K.Clock(proj[1]); raw = P.find(proj[0], SONG['lead']).notes; N, log, falls = Q.apply_edits(raw, 'songs/the-vigilante/edits.txt', ck); M, r = Q.tighten(N, ck, 113 * 3840, falls=set(falls)); M, _ = Q.touch(M, ck)
    assert log['drop'] == 62 and abs(r['swing'] - K.swing(raw)) < .01 and r['spread_after'] < .6 * r['spread_before'] and r['spread_after'] > 5     # tighter, not quantized
    assert r['run_unevenness_ms'][1] < r['run_unevenness_ms'][0] and r['biggest_move'] < 60 and all(n[1] > n[0] and 0 < n[3] < 128 for n in M)
