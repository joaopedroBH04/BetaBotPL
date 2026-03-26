"""
Coletor da API da Camara dos Deputados.
Base URL: https://dadosabertos.camara.leg.br/api/v2

Endpoints utilizados:
  /proposicoes          - Lista de proposicoes com filtros
  /proposicoes/{id}     - Detalhes de uma proposicao
  /proposicoes/{id}/tramitacoes - Historico de tramitacao
  /proposicoes/{id}/autores     - Autores
  /proposicoes/{id}/temas       - Temas tematicos
  /deputados            - Lista de deputados
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any, Optional

import httpx

from .models import FonteDados, Parlamentar, Proposicao, Tramitacao

logger = logging.getLogger(__name__)

BASE_URL = "https://dadosabertos.camara.leg.br/api/v2"
HEADERS = {"Accept": "application/json"}
RATE_LIMIT_DELAY = 0.5  # segundos entre requests (politeness)


class FetcherCamara:
    def __init__(self, timeout: float = 30.0):
        self._timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=BASE_URL,
                headers=HEADERS,
                timeout=self._timeout,
                follow_redirects=True,
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def _get(self, endpoint: str, params: dict | None = None) -> dict[str, Any]:
        """Faz GET com rate limiting e retry basico."""
        client = await self._get_client()
        max_retries = 3

        for tentativa in range(max_retries):
            try:
                resp = await client.get(endpoint, params=params)

                if resp.status_code == 429:
                    wait = 5 * (tentativa + 1)
                    logger.warning(f"Rate limit (429). Aguardando {wait}s...")
                    await asyncio.sleep(wait)
                    continue

                resp.raise_for_status()
                await asyncio.sleep(RATE_LIMIT_DELAY)
                return resp.json()

            except httpx.HTTPStatusError as e:
                if e.response.status_code >= 500 and tentativa < max_retries - 1:
                    logger.warning(f"Erro {e.response.status_code}, retry {tentativa+1}...")
                    await asyncio.sleep(2 * (tentativa + 1))
                    continue
                raise
            except httpx.RequestError as e:
                if tentativa < max_retries - 1:
                    logger.warning(f"Erro de conexao: {e}, retry {tentativa+1}...")
                    await asyncio.sleep(2)
                    continue
                raise

        return {}

    # ─── Proposicoes ───────────────────────────────────────────────────

    async def buscar_proposicoes(
        self,
        data_inicio: Optional[date] = None,
        data_fim: Optional[date] = None,
        tipo: Optional[str] = None,
        keywords: Optional[list[str]] = None,
        pagina: int = 1,
        itens: int = 50,
    ) -> list[Proposicao]:
        """Busca proposicoes com filtros. Retorna lista de Proposicao."""
        params: dict[str, Any] = {
            "pagina": pagina,
            "itens": itens,
            "ordem": "DESC",
            "ordenarPor": "id",
        }

        if data_inicio:
            params["dataInicio"] = data_inicio.isoformat()
        if data_fim:
            params["dataFim"] = data_fim.isoformat()
        if tipo:
            params["siglaTipo"] = tipo
        if keywords:
            params["keywords"] = keywords

        data = await self._get("/proposicoes", params)
        dados = data.get("dados", [])

        proposicoes = []
        for item in dados:
            prop = self._parse_proposicao(item)
            if prop:
                proposicoes.append(prop)

        return proposicoes

    async def buscar_proposicoes_paginado(
        self,
        data_inicio: Optional[date] = None,
        data_fim: Optional[date] = None,
        tipo: Optional[str] = None,
        keywords: Optional[list[str]] = None,
        max_paginas: int = 5,
        itens_por_pagina: int = 50,
    ) -> list[Proposicao]:
        """Busca com paginacao automatica."""
        todas: list[Proposicao] = []

        for pagina in range(1, max_paginas + 1):
            logger.info(f"  Camara: pagina {pagina}/{max_paginas}...")
            lote = await self.buscar_proposicoes(
                data_inicio=data_inicio,
                data_fim=data_fim,
                tipo=tipo,
                keywords=keywords,
                pagina=pagina,
                itens=itens_por_pagina,
            )
            todas.extend(lote)

            if len(lote) < itens_por_pagina:
                break  # ultima pagina

        return todas

    async def detalhar_proposicao(self, prop_id: str) -> Optional[Proposicao]:
        """Busca detalhes completos de uma proposicao."""
        data = await self._get(f"/proposicoes/{prop_id}")
        dados = data.get("dados", {})
        if not dados:
            return None
        return self._parse_proposicao_detalhada(dados)

    async def buscar_temas(self, prop_id: str) -> list[dict]:
        """Busca temas de uma proposicao."""
        data = await self._get(f"/proposicoes/{prop_id}/temas")
        return data.get("dados", [])

    async def buscar_autores(self, prop_id: str) -> list[str]:
        """Busca autores de uma proposicao."""
        data = await self._get(f"/proposicoes/{prop_id}/autores")
        autores = data.get("dados", [])
        return [a.get("nome", "") for a in autores if a.get("nome")]

    async def buscar_tramitacoes(self, prop_id: str) -> list[Tramitacao]:
        """Busca historico de tramitacao."""
        data = await self._get(f"/proposicoes/{prop_id}/tramitacoes")
        tramitacoes = []
        for item in data.get("dados", []):
            tram = Tramitacao(
                proposicao_id=prop_id,
                data=_parse_datetime(item.get("dataHora")),
                descricao=item.get("descricaoTramitacao", ""),
                despacho=item.get("despacho"),
                orgao=item.get("siglaOrgao"),
                situacao=item.get("descricaoSituacao"),
            )
            tramitacoes.append(tram)
        return tramitacoes

    async def enriquecer_proposicao(self, prop: Proposicao) -> Proposicao:
        """Busca temas e autores para enriquecer a proposicao."""
        try:
            temas_data = await self.buscar_temas(prop.source_id)
            prop.tema_ids = [t.get("codTema", 0) for t in temas_data]
            prop.temas = [t.get("tema", "") for t in temas_data if t.get("tema")]
        except Exception as e:
            logger.debug(f"Erro ao buscar temas de {prop.source_id}: {e}")

        try:
            prop.autores = await self.buscar_autores(prop.source_id)
        except Exception as e:
            logger.debug(f"Erro ao buscar autores de {prop.source_id}: {e}")

        return prop

    # ─── Deputados ─────────────────────────────────────────────────────

    async def listar_deputados(
        self, legislatura: Optional[int] = None
    ) -> list[Parlamentar]:
        """Lista deputados ativos (ou de uma legislatura especifica)."""
        params: dict[str, Any] = {"itens": 100, "ordem": "ASC", "ordenarPor": "nome"}
        if legislatura:
            params["idLegislatura"] = legislatura

        data = await self._get("/deputados", params)
        deputados = []
        for item in data.get("dados", []):
            dep = Parlamentar(
                source_id=str(item.get("id", "")),
                source=FonteDados.CAMARA,
                nome_civil=item.get("nome", ""),
                nome_parlamentar=item.get("nome", ""),
                partido=item.get("siglaPartido"),
                uf=item.get("siglaUf"),
                legislatura=legislatura,
                foto_url=item.get("urlFoto"),
            )
            deputados.append(dep)
        return deputados

    # ─── Parsers ───────────────────────────────────────────────────────

    def _parse_proposicao(self, item: dict) -> Optional[Proposicao]:
        """Converte item da API para Proposicao."""
        try:
            prop_id = str(item.get("id", ""))
            sigla_tipo = item.get("siglaTipo", "")
            numero = item.get("numero", 0)
            ano = item.get("ano", 0)

            return Proposicao(
                source_id=prop_id,
                source=FonteDados.CAMARA,
                tipo=sigla_tipo,
                numero=numero,
                ano=ano,
                ementa=item.get("ementa", ""),
                data_apresentacao=_parse_date(item.get("dataApresentacao")),
                url_inteiro_teor=item.get("urlInteiroTeor"),
            )
        except Exception as e:
            logger.warning(f"Erro ao parsear proposicao: {e}")
            return None

    def _parse_proposicao_detalhada(self, item: dict) -> Proposicao:
        """Parse de proposicao com campos detalhados."""
        status = item.get("statusProposicao", {})
        return Proposicao(
            source_id=str(item.get("id", "")),
            source=FonteDados.CAMARA,
            tipo=item.get("siglaTipo", ""),
            numero=item.get("numero", 0),
            ano=item.get("ano", 0),
            ementa=item.get("ementa", ""),
            ementa_detalhada=item.get("ementaDetalhada"),
            situacao_atual=status.get("descricaoSituacao"),
            data_apresentacao=_parse_date(item.get("dataApresentacao")),
            data_ultima_atualizacao=_parse_datetime(status.get("dataHora")),
            url_inteiro_teor=item.get("urlInteiroTeor"),
        )


# ─── Utilidades ────────────────────────────────────────────────────────

def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except (ValueError, AttributeError):
        try:
            return date.fromisoformat(value[:10])
        except (ValueError, AttributeError):
            return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
