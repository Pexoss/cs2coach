import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import economia_util as eu


def rd(n, **k):
    b = {"round": n, "lado": "CT", "saldo_inicial": 5000, "gasto": 4000, "saldo_final": 1000, "equip": 4500, "tipo": "cheia",
         "time_media": 4500, "mates_eco": 0, "mates_cheia": 4, "resultado": "D", "arma": "M4A1-S", "util_total": 0,
         "colete": 0, "capacete": False, "defuser": False, "inim_media": 700, "inim_eco": 5, "inim_cheia": 0,
         "morreu_em": 15.0, "kills": 0}
    b.update(k)
    return b


class TestDinheiro(unittest.TestCase):
    def test_ideias_e_ganhaveis(self):
        eco = {"rounds": [rd(1), rd(2), rd(3, resultado="V", util_total=4, colete=100, capacete=True, defuser=True)], "resumo": {}}
        r = eu.analise_dinheiro(eco)
        titulos = " ".join(i["titulo"] for i in r["ideias"])
        self.assertIn("granada", titulos)
        self.assertIn("Colete", titulos)
        self.assertIn("kit", titulos)
        self.assertEqual([g["round"] for g in r["ganhaveis"]], [1, 2])
        self.assertEqual(r["contra"]["cheia_vs_eco"]["vitorias"], 1)

    def test_dados_antigos(self):
        eco = {"rounds": [{"round": 1, "tipo": "cheia", "resultado": "D"}], "resumo": {}}
        r = eu.analise_dinheiro(eco)
        self.assertFalse(r["tem_dados"])
        self.assertIsNone(eu.analise_dinheiro(None))

    def test_dicas(self):
        eco = {"rounds": [rd(i) for i in range(1, 5)],
               "resumo": {"cheia_sozinho": [], "fora_do_time": [], "dinheiro_parado": [], "eco": {"rounds": 0, "pct_vitoria": None},
                          "cheia": {"rounds": 4, "vitorias": 0, "pct_vitoria": 0}}}
        d, _ = eu.dicas({"economia": eco})
        self.assertTrue(any("granadas" in x["titulo"] for x in d))


if __name__ == "__main__":
    unittest.main()


class TestAoVivoDinheiro(unittest.TestCase):
    def pac(self, rnd, rfase, dinheiro, equip, vida=100, colete=0, win=None, seg=0, placar=(0, 0)):
        w = {"weapon_0": {"name": "weapon_glock", "type": "Pistol", "state": "active", "ammo_clip": 20},
             "weapon_1": {"name": "weapon_ak47", "type": "Rifle", "state": "holstered", "ammo_clip": 30},
             "weapon_2": {"name": "weapon_flashbang", "type": "Grenade", "state": "holstered", "ammo_reserve": 1}}
        r = {"phase": rfase}
        if win:
            r["win_team"] = win
        return {"provider": {"steamid": "1"},
                "map": {"name": "de_dust2", "mode": "competitive", "phase": "live", "round": rnd,
                        "team_ct": {"score": placar[0], "consecutive_round_losses": seg}, "team_t": {"score": placar[1]}},
                "round": r,
                "player": {"steamid": "1", "team": "CT", "name": "n",
                           "state": {"health": vida, "armor": colete, "helmet": False, "money": dinheiro, "equip_value": equip},
                           "match_stats": {"kills": 0, "deaths": 0, "assists": 0}, "weapons": w}}

    def test_fluxo(self):
        import ao_vivo as a, tempfile, pathlib
        a.PASTA_SESSOES = pathlib.Path(tempfile.mkdtemp())
        c = a.Coach("t")
        for _ in range(2):
            c.processar(self.pac(3, "freezetime", 6000, 700, placar=(1, 1)))
        c.processar(self.pac(3, "freezetime", 1200, 4800, placar=(1, 1)))
        c.processar(self.pac(3, "live", 1200, 4800, placar=(1, 1)))
        e = c.estado()
        self.assertEqual(e["dinheiro"]["atual"]["saldo"], 1200)
        self.assertEqual(e["dinheiro"]["atual"]["util_total"], 1)
        self.assertTrue(any(x["tipo"] == "compra" for x in e["alertas"]))
        c.processar(self.pac(3, "over", 1200, 4800, win="T", placar=(1, 1)))
        c.processar(self.pac(4, "freezetime", 3000, 0, seg=1, placar=(1, 2)))
        e = c.estado()
        self.assertEqual(len(e["dinheiro"]["rounds"]), 1)
        r0 = e["dinheiro"]["rounds"][0]
        self.assertEqual((r0["saldo_inicial"], r0["gasto"], r0["resultado"], r0["tipo"]), (6000, 4800, "D", "cheia"))
        self.assertEqual(e["dinheiro"]["projecao"]["bonus"], 1900)
        self.assertTrue(e["dinheiro"]["ideias"])

    def test_conselho_sem_dados(self):
        self.assertEqual(eu.conselho_de_compra(None, "CT")["dicas"], [])
        e = {"saldo": 800, "equip": 200, "colete": 0, "capacete": False, "defuser": False, "classe": "pistola", "util": {"flash": 0, "smoke": 0, "he": 0, "molotov": 0}, "util_total": 0}
        self.assertEqual(eu.conselho_de_compra(e, "CT", 0)["tipo"], "pistola")


class TestRankPorMapa(unittest.TestCase):
    def test_por_mapa(self):
        import pontuacao as pt
        lista = [{"valor": 10, "mapa": "de_mirage", "data": "1"}, {"valor": 14, "mapa": "de_inferno", "data": "2"},
                 {"valor": 0, "mapa": "de_nuke", "data": "3"}, {"valor": 12, "mapa": "de_mirage", "data": "4"}]
        r = pt.por_mapa(lista)
        self.assertEqual(r["atual"], {"mapa": "de_mirage", "valor": 12})
        self.assertEqual(r["melhor_mapa"], {"mapa": "de_inferno", "valor": 14})
        self.assertEqual(r["mapas"]["de_mirage"]["partidas"], 2)
        self.assertNotIn("de_nuke", r["mapas"])
        self.assertEqual(pt.por_mapa([]), {})
