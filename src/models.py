"""
Modelos de dados do Monitor Legislativo Abrasel (Beta).
Usa Pydantic v2 para validacao e serializacao.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class NivelRelevancia(str, Enum):
    ALTA = "Alta"
    MEDIA = "Media"
    BAIXA = "Baixa"
    IRRELEVANTE = "Irrelevante"


class FonteDados(str, Enum):
    CAMARA = "CAMARA"
    SENADO = "SENADO"
    ALESP = "ALESP"
    ALERJ = "ALERJ"
    ALMG = "ALMG"
    ALRS = "ALRS"
    ALEP = "ALEP"


class Proposicao(BaseModel):
    source_id: str = Field(description="ID original na API de origem")
    source: FonteDados
    tipo: str = Field(description="PL, PEC, PLP, PDC, MPV, EMC, etc.")
    numero: int
    ano: int
    ementa: str = ""
    ementa_detalhada: Optional[str] = None
    situacao_atual: Optional[str] = None
    data_apresentacao: Optional[date] = None
    data_ultima_atualizacao: Optional[datetime] = None
    url_inteiro_teor: Optional[str] = None
    autores: list[str] = Field(default_factory=list)
    temas: list[str] = Field(default_factory=list)
    tema_ids: list[int] = Field(default_factory=list)

    # Campos preenchidos pelo scoring engine
    keywords_matched: list[str] = Field(default_factory=list)
    exclusion_matched: list[str] = Field(default_factory=list)
    relevancia_score: int = 0
    relevancia_nivel: NivelRelevancia = NivelRelevancia.IRRELEVANTE

    @property
    def sigla_completa(self) -> str:
        return f"{self.tipo} {self.numero}/{self.ano}"

    def resumo(self) -> str:
        cor_nivel = {
            NivelRelevancia.ALTA: "\033[91m",      # vermelho
            NivelRelevancia.MEDIA: "\033[93m",      # amarelo
            NivelRelevancia.BAIXA: "\033[94m",      # azul
            NivelRelevancia.IRRELEVANTE: "\033[90m", # cinza
        }
        reset = "\033[0m"
        cor = cor_nivel.get(self.relevancia_nivel, "")

        linhas = [
            f"{cor}{'='*70}{reset}",
            f"{cor}[{self.relevancia_nivel.value}] Score: {self.relevancia_score} | "
            f"{self.sigla_completa} ({self.source.value}){reset}",
            f"  Ementa: {self.ementa[:200]}{'...' if len(self.ementa) > 200 else ''}",
        ]
        if self.autores:
            linhas.append(f"  Autores: {', '.join(self.autores[:3])}")
        if self.situacao_atual:
            linhas.append(f"  Situacao: {self.situacao_atual}")
        if self.keywords_matched:
            linhas.append(f"  Keywords: {', '.join(self.keywords_matched)}")
        if self.exclusion_matched:
            linhas.append(f"  Exclusao: {', '.join(self.exclusion_matched)}")
        if self.temas:
            linhas.append(f"  Temas: {', '.join(self.temas)}")
        if self.data_apresentacao:
            linhas.append(f"  Apresentacao: {self.data_apresentacao.isoformat()}")
        if self.url_inteiro_teor:
            linhas.append(f"  Link: {self.url_inteiro_teor}")

        return "\n".join(linhas)


class Tramitacao(BaseModel):
    proposicao_id: str
    data: Optional[datetime] = None
    descricao: str = ""
    despacho: Optional[str] = None
    orgao: Optional[str] = None
    situacao: Optional[str] = None


class Parlamentar(BaseModel):
    source_id: str
    source: FonteDados
    nome_civil: str
    nome_parlamentar: str
    partido: Optional[str] = None
    uf: Optional[str] = None
    legislatura: Optional[int] = None
    foto_url: Optional[str] = None
    email: Optional[str] = None


class ResultadoBusca(BaseModel):
    total_coletado: int = 0
    total_relevantes: int = 0
    proposicoes: list[Proposicao] = Field(default_factory=list)
    fonte: FonteDados = FonteDados.CAMARA
    tempo_execucao_seg: float = 0.0

    def resumo_execucao(self) -> str:
        linhas = [
            "",
            "=" * 70,
            f"  RESULTADO DA BUSCA - {self.fonte.value}",
            "=" * 70,
            f"  Total coletado da API: {self.total_coletado}",
            f"  Relevantes (score >= 1): {self.total_relevantes}",
            f"  Tempo de execucao: {self.tempo_execucao_seg:.1f}s",
            "",
        ]

        por_nivel = {}
        for p in self.proposicoes:
            nivel = p.relevancia_nivel.value
            por_nivel[nivel] = por_nivel.get(nivel, 0) + 1

        for nivel in ["Alta", "Media", "Baixa", "Irrelevante"]:
            qtd = por_nivel.get(nivel, 0)
            if qtd > 0:
                linhas.append(f"    {nivel}: {qtd}")

        linhas.append("=" * 70)
        return "\n".join(linhas)
