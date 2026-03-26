"""
Motor de Relevancia (Scoring Engine) do Monitor Legislativo Abrasel.
Classifica proposicoes por relevancia ao setor de alimentacao fora do lar.

Regras de scoring (RN02 do documento):
  - Palavra-chave primaria: 3 pts
  - Palavra-chave secundaria: 1 pt
  - Tema associado (API Camara): 2 pts
  - Autor aliado: 2 pts (futuro)
  - Score >= 5 = Alta, 3-4 = Media, 1-2 = Baixa, 0 = Irrelevante
  - Negative keywords rebaixam o score se nao houver contexto positivo
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml

from .models import NivelRelevancia, Proposicao


def _normalizar(texto: str) -> str:
    """Remove acentos, converte para minusculo e limpa espacos extras."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.lower().strip()


def _carregar_keywords(config_path: str | Path | None = None) -> dict[str, Any]:
    """Carrega o arquivo keywords.yaml."""
    if config_path is None:
        config_path = Path(__file__).parent.parent / "config" / "keywords.yaml"
    config_path = Path(config_path)
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


class ScoringEngine:
    def __init__(self, config_path: str | Path | None = None):
        cfg = _carregar_keywords(config_path)

        # Flatten das keywords primarias
        self.primarias: list[str] = []
        for categoria, termos in cfg.get("primarias", {}).items():
            self.primarias.extend([_normalizar(t) for t in termos])

        # Flatten das keywords secundarias
        self.secundarias: list[str] = []
        for categoria, termos in cfg.get("secundarias", {}).items():
            self.secundarias.extend([_normalizar(t) for t in termos])

        # Temas monitorados
        self.temas_monitorados: set[int] = set()
        for codigo in cfg.get("temas_camara", {}):
            self.temas_monitorados.add(int(codigo))

        # Exclusao
        self.exclusao: list[str] = [
            _normalizar(t) for t in cfg.get("exclusao", [])
        ]

        # Pesos e limiares
        scoring_cfg = cfg.get("scoring", {})
        self.peso_primaria = scoring_cfg.get("peso_primaria", 3)
        self.peso_secundaria = scoring_cfg.get("peso_secundaria", 1)
        self.peso_tema = scoring_cfg.get("peso_tema", 2)
        self.peso_autor_aliado = scoring_cfg.get("peso_autor_aliado", 2)
        self.limiar_alta = scoring_cfg.get("limiar_alta", 5)
        self.limiar_media = scoring_cfg.get("limiar_media", 3)
        self.limiar_baixa = scoring_cfg.get("limiar_baixa", 1)

        # Pre-compilar regex para performance
        self._regex_primarias = self._compilar_padroes(self.primarias)
        self._regex_secundarias = self._compilar_padroes(self.secundarias)
        self._regex_exclusao = self._compilar_padroes(self.exclusao)

    def _compilar_padroes(self, termos: list[str]) -> list[tuple[str, re.Pattern]]:
        """Compila regex com word boundary para cada termo.
        Usa \\w* apos o termo para capturar plurais e variantes
        (ex: restaurante -> restaurantes, bar -> bares).
        """
        padroes = []
        for termo in termos:
            escaped = re.escape(termo)
            pattern = re.compile(rf"\b{escaped}\w*", re.IGNORECASE)
            padroes.append((termo, pattern))
        return padroes

    def _match_termos(
        self, texto: str, padroes: list[tuple[str, re.Pattern]]
    ) -> list[str]:
        """Retorna lista de termos encontrados no texto."""
        matched = []
        for termo, pattern in padroes:
            if pattern.search(texto):
                matched.append(termo)
        return matched

    def classificar(self, proposicao: Proposicao) -> Proposicao:
        """Aplica o scoring e classifica a proposicao."""
        # Texto completo para busca
        texto_busca = _normalizar(
            f"{proposicao.ementa} {proposicao.ementa_detalhada or ''}"
        )

        score = 0
        keywords_matched: list[str] = []

        # Match de palavras primarias
        primarias_found = self._match_termos(texto_busca, self._regex_primarias)
        for termo in primarias_found:
            score += self.peso_primaria
            keywords_matched.append(f"[P] {termo}")

        # Match de palavras secundarias
        secundarias_found = self._match_termos(texto_busca, self._regex_secundarias)
        for termo in secundarias_found:
            score += self.peso_secundaria
            keywords_matched.append(f"[S] {termo}")

        # Match de temas (API da Camara)
        for tema_id in proposicao.tema_ids:
            if tema_id in self.temas_monitorados:
                score += self.peso_tema
                keywords_matched.append(f"[T] tema_{tema_id}")

        # Verificar exclusao
        exclusao_found = self._match_termos(texto_busca, self._regex_exclusao)

        # Se SÓ tem termos de exclusao e nenhuma keyword positiva, rebaixa
        if exclusao_found and not primarias_found and not secundarias_found:
            score = max(0, score - 2)

        # Classificar nivel
        if score >= self.limiar_alta:
            nivel = NivelRelevancia.ALTA
        elif score >= self.limiar_media:
            nivel = NivelRelevancia.MEDIA
        elif score >= self.limiar_baixa:
            nivel = NivelRelevancia.BAIXA
        else:
            nivel = NivelRelevancia.IRRELEVANTE

        # Atualizar proposicao
        proposicao.relevancia_score = score
        proposicao.relevancia_nivel = nivel
        proposicao.keywords_matched = keywords_matched
        proposicao.exclusion_matched = exclusao_found

        return proposicao

    def classificar_lote(
        self, proposicoes: list[Proposicao]
    ) -> list[Proposicao]:
        """Classifica uma lista de proposicoes e retorna ordenada por score."""
        for p in proposicoes:
            self.classificar(p)
        return sorted(proposicoes, key=lambda x: x.relevancia_score, reverse=True)
