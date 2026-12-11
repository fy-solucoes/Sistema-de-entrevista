import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import shutil  # noqa: E402
import tempfile  # noqa: E402

import config  # noqa: E402

config.PASTA_TEXTOS = Path(tempfile.mkdtemp()) / "textos"  # testes não mexem nas fotos reais

import fotos  # noqa: E402


class TestFotos(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.antiga = config.PASTA_TEXTOS
        config.PASTA_TEXTOS = self.base / "textos"
        self.origem = self.base / "origem"
        self.origem.mkdir()

    def tearDown(self):
        config.PASTA_TEXTOS = self.antiga
        shutil.rmtree(self.base, ignore_errors=True)

    def img(self, nome="a.jpg", tamanho=100) -> Path:
        p = self.origem / nome
        p.write_bytes(b"\xff\xd8" + b"0" * tamanho)
        return p

    def test_adicionar_copia_e_lista(self):
        f = fotos.adicionar(self.img(), "Fachada")
        self.assertEqual(f["nome"], "Fachada")
        self.assertTrue((fotos.pasta() / f["arquivo"]).is_file())
        self.assertTrue(f["arquivo"].endswith(".jpg"))
        self.assertEqual([x["id"] for x in fotos.listar()], [f["id"]])
        self.assertTrue((fotos.pasta() / "fotos.json").is_file())

    def test_adicionar_valida(self):
        with self.assertRaisesRegex(ValueError, "JPG, PNG ou WEBP"):
            fotos.adicionar(self.img("a.gif"), "x")
        with self.assertRaisesRegex(ValueError, "não encontrada"):
            fotos.adicionar(self.origem / "sumiu.png", "x")
        grande = self.origem / "g.png"
        with open(grande, "wb") as fh:
            fh.truncate(fotos.TAMANHO_MAX + 1)
        with self.assertRaisesRegex(ValueError, "15 MB"):
            fotos.adicionar(grande, "x")
        self.assertEqual(fotos.listar(), [])

    def test_nome_repetido_ganha_numero(self):
        a = fotos.adicionar(self.img("a.jpg"), "Sala")
        b = fotos.adicionar(self.img("b.png"), "sala")
        self.assertEqual(b["nome"], "sala (2)")
        self.assertEqual(fotos.renomear(a["id"], "  Sala   nova ")["nome"], "Sala nova")
        self.assertEqual(fotos.renomear(b["id"], "Sala nova")["nome"], "Sala nova (2)")

    def test_remover_apaga_arquivo_e_uso(self):
        a = fotos.adicionar(self.img("a.jpg"), "A")
        b = fotos.adicionar(self.img("b.webp"), "B")
        fotos.definir_uso("convite", [a["id"], b["id"]])
        fotos.definir_uso("endereco", [a["id"]])
        fotos.remover(a["id"])
        self.assertFalse((fotos.pasta() / a["arquivo"]).exists())
        self.assertEqual([x["id"] for x in fotos.listar()], [b["id"]])
        self.assertEqual(fotos.uso(), {"convite": [b["id"]]})
        with self.assertRaises(ValueError):
            fotos.remover("nao-existe")

    def test_definir_uso_ordem_max_e_ignora(self):
        ids = [fotos.adicionar(self.img(f"{n}.jpg"), str(n))["id"] for n in range(3)]
        gravado = fotos.definir_uso("convite", [ids[2], "xxx", ids[2], ids[0], ids[1]])
        self.assertEqual(gravado, [ids[2], ids[0]])
        self.assertEqual(fotos.uso()["convite"], [ids[2], ids[0]])
        caminhos = fotos.fotos_para("convite")
        self.assertEqual([Path(c).name for c in caminhos], [f"{ids[2]}.jpg", f"{ids[0]}.jpg"])
        self.assertTrue(all(Path(c).is_absolute() for c in caminhos))
        fotos.definir_uso("convite", [])
        self.assertEqual(fotos.fotos_para("convite"), [])
        self.assertEqual(fotos.fotos_para("lembrete_hoje"), [])
        with self.assertRaises(ValueError):
            fotos.definir_uso("inventada", ids)

    def test_fotos_para_pula_arquivo_sumido(self):
        a = fotos.adicionar(self.img("a.jpg"), "A")
        b = fotos.adicionar(self.img("b.jpg"), "B")
        fotos.definir_uso("lembrete_vespera", [a["id"], b["id"]])
        (fotos.pasta() / a["arquivo"]).unlink()
        self.assertEqual([Path(c).name for c in fotos.fotos_para("lembrete_vespera")], [b["arquivo"]])

    def test_migracao_idempotente(self):
        config.PASTA_TEXTOS.mkdir(parents=True)
        antiga = config.PASTA_TEXTOS / "imagem_convite.png"
        antiga.write_bytes(b"png")
        cfg = {"imagem_convite": str(antiga)}
        self.assertTrue(fotos.migrar_imagem_convite(cfg))
        self.assertEqual(cfg, {"imagem_convite": str(antiga)})  # não mexe no cfg
        lst = fotos.listar()
        self.assertEqual([f["nome"] for f in lst], ["Convite"])
        self.assertEqual(fotos.uso()["convite"], [lst[0]["id"]])
        self.assertFalse(fotos.migrar_imagem_convite(cfg))
        self.assertEqual(len(fotos.listar()), 1)
        # apagou da galeria: não volta sozinha
        fotos.remover(lst[0]["id"])
        self.assertFalse(fotos.migrar_imagem_convite(cfg))
        self.assertEqual(fotos.listar(), [])

    def test_migracao_sem_imagem(self):
        self.assertFalse(fotos.migrar_imagem_convite({}))
        self.assertFalse(fotos.migrar_imagem_convite({"imagem_convite": ""}))
        self.assertFalse(fotos.migrar_imagem_convite({"imagem_convite": str(self.origem / "sumiu.jpg")}))
        self.assertEqual(fotos.listar(), [])

    def test_migracao_mantem_foto_ja_escolhida(self):
        a = fotos.adicionar(self.img("a.jpg"), "A")
        b = fotos.adicionar(self.img("b.jpg"), "B")
        fotos.definir_uso("convite", [a["id"], b["id"]])
        self.assertTrue(fotos.migrar_imagem_convite({"imagem_convite": str(self.img("velha.jpg"))}))
        conv = fotos.uso()["convite"]
        self.assertEqual(len(conv), fotos.MAX_POR_MENSAGEM)
        self.assertEqual(conv[1], a["id"])

    def test_json_estragado_comeca_vazio(self):
        fotos.pasta().mkdir(parents=True)
        (fotos.pasta() / "fotos.json").write_text("{ isso não é json", encoding="utf-8")
        self.assertEqual(fotos.listar(), [])
        self.assertEqual(fotos.fotos_para("convite"), [])
        f = fotos.adicionar(self.img(), "Nova")
        self.assertEqual([x["id"] for x in fotos.listar()], [f["id"]])
        (fotos.pasta() / "fotos.json").write_text('["lista"]', encoding="utf-8")
        self.assertEqual(fotos.listar(), [])
        (fotos.pasta() / "fotos.json").write_text(
            '{"fotos": [{"id": "x", "arquivo": "x.jpg"}, 5], "uso": {"convite": ["x", "y"], "outra": ["x"]}}',
            encoding="utf-8")
        self.assertEqual(fotos.listar(), [{"id": "x", "nome": "Foto", "arquivo": "x.jpg"}])
        self.assertEqual(fotos.uso(), {"convite": ["x"]})
        self.assertEqual(list(fotos.pasta().glob("*.tmp")), [])

    def test_chaves(self):
        self.assertEqual(set(fotos.CHAVES), {"convite", "confirmado", "endereco", "lembrete_vespera",
                                             "lembrete_sem_resposta", "lembrete_hoje", "aviso_feriado"})


class TestJanela(unittest.TestCase):
    def test_abre_e_fecha(self):
        try:
            import tkinter as tk
            raiz = tk.Tk()
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"sem tela: {e}")
        base = Path(tempfile.mkdtemp())
        antiga = config.PASTA_TEXTOS
        config.PASTA_TEXTOS = base / "textos"
        try:
            raiz.withdraw()
            raiz.log = lambda txt: None
            img = base / "a.png"
            try:
                from PIL import Image
                Image.new("RGB", (40, 30), "orange").save(img)
            except ImportError:
                img.write_bytes(b"png")
            f = fotos.adicionar(img, "Teste")
            fotos.definir_uso("endereco", [f["id"]])
            jan = fotos.abrir_janela(raiz)
            jan.update_idletasks()
            jan.destroy()
            self.assertEqual(fotos.uso(), {"endereco": [f["id"]]})
        finally:
            raiz.destroy()
            config.PASTA_TEXTOS = antiga
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
