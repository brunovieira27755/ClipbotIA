"""Offline synthetic PT-BR coverage; no media, model or credentials."""
from itertools import combinations
from random import Random
import unittest
from unittest.mock import patch

from worker import editorial


_DIALOGUE = [
    (
        "Uma moradora descreveu a praça e explicou a rotina do bairro.",
        "Mas uma virada aconteceu quando ouviu o vizinho falar do projeto.",
        "Então finalmente descobri o resultado incrível, o segredo da feira.",
        "A última banca fechou e a reunião terminou com uma decisão.",
    ),
    (
        "O professor apresentou o experimento e separou os materiais.",
        "Porém o primeiro teste deu errado, nossa, ninguém esperava isso.",
        "Caramba, aconteceu uma virada: finalmente descobri a verdade.",
        "A turma anotou a medida e encerrou a demonstração.",
    ),
    (
        "A capitã reuniu a equipe e mostrou o mapa do percurso.",
        "Mas aconteceu uma virada porque começou a chover no treino.",
        "Espera, sério? Finalmente saiu o resultado incrível da prova.",
        "A equipe voltou ao vestiário ao fim da competição.",
    ),
    (
        "A cozinheira lavou os ingredientes e preparou a mesa.",
        "Mas aconteceu uma virada: o forno não estava quente.",
        "Agora descobri o segredo; o resultado ficou incrível, finalmente.",
        "Ela distribuiu os pratos e encerrou a aula de cozinha.",
    ),
    (
        "O fotógrafo marcou a posição da luz antes de entrar na sala.",
        "Então aconteceu uma virada porque a janela mudou a iluminação.",
        "Olha, caramba, agora descobri um resultado incrível com a sombra.",
        "O retrato foi entregue e a sessão terminou.",
    ),
]


def transcript(groups, gap=40):
    """Each group has two valid disjoint windows and a high-scoring bridge."""
    return [
        {"start": g * (160 + gap) + i * 40,
         "end": g * (160 + gap) + (i + 1) * 40, "text": line}
        for g in range(groups)
        for i, line in enumerate(_DIALOGUE[g % len(_DIALOGUE)])
    ]


def legacy_selection(segments, duration, count):
    # Preserve current candidate validation and scores, disable only repair.
    with patch.object(editorial, "_best_non_overlapping_batch", return_value=[]):
        return editorial.select_contextual_clips(segments, duration, count, 80)


class EditorialBatchTests(unittest.TestCase):
    def test_five_ranked_bridges_do_not_strand_ten_valid_cuts(self):
        source = transcript(5)
        legacy = legacy_selection(source, 960, 10)
        clips = editorial.select_contextual_clips(source, 960, 10, 80)
        self.assertEqual(len(legacy), 5)
        self.assertEqual(
            [(c["start"], c["end"]) for c in clips],
            [(shift + delta, shift + delta + 80) for shift in range(0, 1000, 200)
             for delta in (0, 80)],
        )
        self.assertTrue(all(c["text"].endswith(".") for c in clips))

    def test_no_extra_windows_when_there_is_no_more_complete_speech(self):
        source = [{"start": 0, "end": 80, "text": "Há uma única história completa."}]
        self.assertEqual(editorial.select_contextual_clips(source, 500, 10),
                         legacy_selection(source, 500, 10))

    def test_common_one_clip_path_keeps_existing_rank(self):
        source = transcript(1)
        with patch.object(editorial, "_best_non_overlapping_batch") as repair:
            clips = editorial.select_contextual_clips(source, 160, 1)
        repair.assert_not_called()
        self.assertEqual([(c["start"], c["end"]) for c in clips], [(40, 120)])

    def test_model_cannot_reduce_count_or_receive_more_than_eight_candidates(self):
        source = transcript(5)
        # A ranker promoting a bridge must not reduce a ten-cut baseline.
        with patch.object(editorial, "_gpt_enabled", return_value=True), \
             patch.object(editorial, "_query_gpt",
                          side_effect=lambda p: list(reversed(range(len(p["candidates"]))))) as query:
            clips = editorial.select_contextual_clips(source, 960, 10, use_gpt=True)
        query.assert_called_once()
        self.assertEqual(len(query.call_args.args[0]["candidates"]), 8)
        self.assertEqual(len(clips), 10)

    def test_repair_matches_exhaustive_cardinality_then_score(self):
        rng = Random(811)
        for _ in range(120):
            candidates = []
            for _ in range(rng.randrange(1, 10)):
                start = rng.randrange(120)
                candidates.append({"start": start, "end": start + rng.randrange(70, 91),
                                   "score": rng.randrange(10000) / 100})
            target = rng.randrange(1, 6)

            def measure(group):
                return len(group), sum(round(x["score"] * 100) for x in group)

            def admissible(group):
                group = sorted(group, key=lambda x: x["start"])
                return all(a["end"] <= b["start"] for a, b in zip(group, group[1:]))

            expected = max(
                measure(group) for k in range(target + 1)
                for group in combinations(candidates, k) if admissible(group)
            )
            actual = editorial._best_non_overlapping_batch(candidates, target)
            self.assertTrue(admissible(actual))
            self.assertEqual(measure(actual), expected)
