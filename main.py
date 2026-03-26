"""
=============================================================================
  VIGILIA LEGISLATIVA ABRASEL - Bot Beta v0.1
  Monitor Legislativo para o Setor de Alimentacao Fora do Lar
=============================================================================

  Uso: python main.py

  Este e um prototipo funcional que demonstra:
  1. Coleta de proposicoes da Camara dos Deputados (API REST)
  2. Coleta de materias do Senado Federal (API OpenData)
  3. Classificacao automatica por relevancia ao setor A&B
  4. Exibicao colorida com scoring e keywords matched
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from datetime import date, timedelta

from src.fetcher_camara import FetcherCamara
from src.fetcher_senado import FetcherSenado
from src.models import FonteDados, NivelRelevancia, ResultadoBusca
from src.scoring import ScoringEngine

# Configuracao de logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# Cores ANSI
BOLD = "\033[1m"
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
GRAY = "\033[90m"
RESET = "\033[0m"

BANNER = f"""
{CYAN}{BOLD}
  ╔══════════════════════════════════════════════════════════════════╗
  ║                                                                ║
  ║        VIGILIA LEGISLATIVA ABRASEL - Bot Beta v0.1             ║
  ║                                                                ║
  ║   Monitor Legislativo para o Setor de Alimentacao Fora do Lar  ║
  ║                                                                ║
  ╚══════════════════════════════════════════════════════════════════╝
{RESET}
"""

MENU = f"""
{BOLD}  ═══ MENU PRINCIPAL ═══{RESET}

  {GREEN}[1]{RESET} Buscar proposicoes RECENTES da Camara (ultimos 30 dias)
  {GREEN}[2]{RESET} Buscar proposicoes da Camara por PERIODO
  {GREEN}[3]{RESET} Buscar materias RECENTES do Senado
  {GREEN}[4]{RESET} Buscar por PALAVRA-CHAVE na Camara
  {GREEN}[5]{RESET} Varredura COMPLETA (Camara + Senado recentes)
  {GREEN}[6]{RESET} Listar DEPUTADOS atuais
  {GREEN}[7]{RESET} Listar SENADORES atuais
  {GREEN}[8]{RESET} Detalhar proposicao da Camara por ID
  {GREEN}[9]{RESET} Ver tramitacao de proposicao da Camara

  {RED}[0]{RESET} Sair
"""


def exibir_proposicoes(proposicoes, mostrar_irrelevantes=False):
    """Exibe proposicoes formatadas no terminal."""
    exibidas = 0
    for p in proposicoes:
        if not mostrar_irrelevantes and p.relevancia_nivel == NivelRelevancia.IRRELEVANTE:
            continue
        print(p.resumo())
        exibidas += 1

    if exibidas == 0:
        print(f"\n  {YELLOW}Nenhuma proposicao relevante encontrada.{RESET}")
        if not mostrar_irrelevantes:
            total_irr = sum(
                1 for p in proposicoes
                if p.relevancia_nivel == NivelRelevancia.IRRELEVANTE
            )
            if total_irr > 0:
                print(f"  ({total_irr} proposicoes classificadas como Irrelevante foram ocultadas)")
    return exibidas


async def buscar_camara_recentes(scoring: ScoringEngine):
    """Opcao 1: Buscar proposicoes recentes da Camara."""
    fetcher = FetcherCamara()
    try:
        hoje = date.today()
        inicio = hoje - timedelta(days=30)
        print(f"\n  {CYAN}Buscando proposicoes da Camara de {inicio} a {hoje}...{RESET}\n")

        t0 = time.time()
        proposicoes = await fetcher.buscar_proposicoes_paginado(
            data_inicio=inicio,
            data_fim=hoje,
            max_paginas=3,
            itens_por_pagina=50,
        )

        # Enriquecer as primeiras 20 com temas (para nao demorar muito no beta)
        print(f"  {CYAN}Enriquecendo proposicoes com temas e autores...{RESET}")
        for p in proposicoes[:20]:
            await fetcher.enriquecer_proposicao(p)

        # Classificar
        proposicoes = scoring.classificar_lote(proposicoes)
        elapsed = time.time() - t0

        resultado = ResultadoBusca(
            total_coletado=len(proposicoes),
            total_relevantes=sum(1 for p in proposicoes if p.relevancia_score >= 1),
            proposicoes=proposicoes,
            fonte=FonteDados.CAMARA,
            tempo_execucao_seg=elapsed,
        )
        print(resultado.resumo_execucao())
        exibir_proposicoes(proposicoes)

        mostrar = input(f"\n  {YELLOW}Mostrar tambem as irrelevantes? (s/N): {RESET}").strip().lower()
        if mostrar == "s":
            exibir_proposicoes(proposicoes, mostrar_irrelevantes=True)

    finally:
        await fetcher.close()


async def buscar_camara_periodo(scoring: ScoringEngine):
    """Opcao 2: Buscar por periodo."""
    fetcher = FetcherCamara()
    try:
        print(f"\n  {CYAN}Informe o periodo (formato: AAAA-MM-DD){RESET}")
        inicio_str = input("  Data inicio: ").strip()
        fim_str = input("  Data fim: ").strip()

        try:
            inicio = date.fromisoformat(inicio_str)
            fim = date.fromisoformat(fim_str)
        except ValueError:
            print(f"  {RED}Formato de data invalido! Use AAAA-MM-DD{RESET}")
            return

        tipo = input(f"  Tipo (PL/PEC/PLP/PDC/MPV ou ENTER para todos): ").strip().upper() or None
        max_pag = input(f"  Max paginas (1-10, padrao 3): ").strip()
        max_pag = int(max_pag) if max_pag.isdigit() else 3
        max_pag = min(max(max_pag, 1), 10)

        print(f"\n  {CYAN}Buscando de {inicio} a {fim}...{RESET}\n")
        t0 = time.time()

        proposicoes = await fetcher.buscar_proposicoes_paginado(
            data_inicio=inicio,
            data_fim=fim,
            tipo=tipo,
            max_paginas=max_pag,
        )

        print(f"  {CYAN}Enriquecendo...{RESET}")
        for p in proposicoes[:20]:
            await fetcher.enriquecer_proposicao(p)

        proposicoes = scoring.classificar_lote(proposicoes)
        elapsed = time.time() - t0

        resultado = ResultadoBusca(
            total_coletado=len(proposicoes),
            total_relevantes=sum(1 for p in proposicoes if p.relevancia_score >= 1),
            proposicoes=proposicoes,
            fonte=FonteDados.CAMARA,
            tempo_execucao_seg=elapsed,
        )
        print(resultado.resumo_execucao())
        exibir_proposicoes(proposicoes)

    finally:
        await fetcher.close()


async def buscar_senado_recentes(scoring: ScoringEngine):
    """Opcao 3: Buscar materias recentes do Senado."""
    fetcher = FetcherSenado()
    try:
        print(f"\n  {CYAN}Buscando materias do Senado ({date.today().year})...{RESET}\n")

        t0 = time.time()
        proposicoes = await fetcher.buscar_materias_recentes()

        proposicoes = scoring.classificar_lote(proposicoes)
        elapsed = time.time() - t0

        resultado = ResultadoBusca(
            total_coletado=len(proposicoes),
            total_relevantes=sum(1 for p in proposicoes if p.relevancia_score >= 1),
            proposicoes=proposicoes,
            fonte=FonteDados.SENADO,
            tempo_execucao_seg=elapsed,
        )
        print(resultado.resumo_execucao())
        exibir_proposicoes(proposicoes)

    finally:
        await fetcher.close()


async def buscar_camara_keyword(scoring: ScoringEngine):
    """Opcao 4: Buscar por palavra-chave."""
    fetcher = FetcherCamara()
    try:
        print(f"\n  {CYAN}Busca por palavra-chave na Camara dos Deputados{RESET}")
        kw = input("  Palavra-chave: ").strip()
        if not kw:
            print(f"  {RED}Palavra-chave vazia!{RESET}")
            return

        print(f"\n  {CYAN}Buscando '{kw}'...{RESET}\n")
        t0 = time.time()

        proposicoes = await fetcher.buscar_proposicoes_paginado(
            keywords=[kw],
            max_paginas=3,
        )

        print(f"  {CYAN}Enriquecendo...{RESET}")
        for p in proposicoes[:15]:
            await fetcher.enriquecer_proposicao(p)

        proposicoes = scoring.classificar_lote(proposicoes)
        elapsed = time.time() - t0

        resultado = ResultadoBusca(
            total_coletado=len(proposicoes),
            total_relevantes=sum(1 for p in proposicoes if p.relevancia_score >= 1),
            proposicoes=proposicoes,
            fonte=FonteDados.CAMARA,
            tempo_execucao_seg=elapsed,
        )
        print(resultado.resumo_execucao())
        exibir_proposicoes(proposicoes, mostrar_irrelevantes=True)

    finally:
        await fetcher.close()


async def varredura_completa(scoring: ScoringEngine):
    """Opcao 5: Varredura Camara + Senado."""
    print(f"\n  {CYAN}{BOLD}=== VARREDURA COMPLETA ==={RESET}")
    print(f"  {CYAN}Coletando das duas casas legislativas...{RESET}\n")

    t0 = time.time()
    todas_proposicoes = []

    # Camara
    fetcher_cam = FetcherCamara()
    try:
        hoje = date.today()
        inicio = hoje - timedelta(days=15)
        print(f"  {CYAN}[1/2] Camara dos Deputados...{RESET}")
        props_camara = await fetcher_cam.buscar_proposicoes_paginado(
            data_inicio=inicio, data_fim=hoje, max_paginas=2
        )
        print(f"  {CYAN}  Enriquecendo top 15...{RESET}")
        for p in props_camara[:15]:
            await fetcher_cam.enriquecer_proposicao(p)
        todas_proposicoes.extend(props_camara)
        print(f"  {GREEN}  Camara: {len(props_camara)} proposicoes coletadas{RESET}")
    finally:
        await fetcher_cam.close()

    # Senado
    fetcher_sen = FetcherSenado()
    try:
        print(f"  {CYAN}[2/2] Senado Federal...{RESET}")
        props_senado = await fetcher_sen.buscar_materias_recentes()
        todas_proposicoes.extend(props_senado)
        print(f"  {GREEN}  Senado: {len(props_senado)} materias coletadas{RESET}")
    finally:
        await fetcher_sen.close()

    # Classificar tudo
    todas_proposicoes = scoring.classificar_lote(todas_proposicoes)
    elapsed = time.time() - t0

    resultado = ResultadoBusca(
        total_coletado=len(todas_proposicoes),
        total_relevantes=sum(1 for p in todas_proposicoes if p.relevancia_score >= 1),
        proposicoes=todas_proposicoes,
        fonte=FonteDados.CAMARA,
        tempo_execucao_seg=elapsed,
    )
    print(resultado.resumo_execucao())
    exibir_proposicoes(todas_proposicoes)


async def listar_deputados():
    """Opcao 6: Listar deputados atuais."""
    fetcher = FetcherCamara()
    try:
        print(f"\n  {CYAN}Buscando deputados em exercicio...{RESET}\n")
        deputados = await fetcher.listar_deputados()

        for d in deputados[:30]:
            print(f"  {d.nome_parlamentar} ({d.partido}/{d.uf})")

        print(f"\n  {GREEN}Total: {len(deputados)} deputados{RESET}")
        if len(deputados) > 30:
            print(f"  (mostrando os 30 primeiros)")
    finally:
        await fetcher.close()


async def listar_senadores():
    """Opcao 7: Listar senadores atuais."""
    fetcher = FetcherSenado()
    try:
        print(f"\n  {CYAN}Buscando senadores em exercicio...{RESET}\n")
        senadores = await fetcher.listar_senadores_atuais()

        for s in senadores:
            print(f"  {s.nome_parlamentar} ({s.partido}/{s.uf})")

        print(f"\n  {GREEN}Total: {len(senadores)} senadores{RESET}")
    finally:
        await fetcher.close()


async def detalhar_proposicao_camara(scoring: ScoringEngine):
    """Opcao 8: Detalhar proposicao por ID."""
    fetcher = FetcherCamara()
    try:
        prop_id = input(f"\n  {CYAN}ID da proposicao na Camara: {RESET}").strip()
        if not prop_id:
            return

        print(f"\n  {CYAN}Buscando detalhes...{RESET}\n")
        prop = await fetcher.detalhar_proposicao(prop_id)
        if prop is None:
            print(f"  {RED}Proposicao nao encontrada!{RESET}")
            return

        await fetcher.enriquecer_proposicao(prop)
        scoring.classificar(prop)
        print(prop.resumo())

    finally:
        await fetcher.close()


async def ver_tramitacao_camara():
    """Opcao 9: Ver tramitacao de proposicao."""
    fetcher = FetcherCamara()
    try:
        prop_id = input(f"\n  {CYAN}ID da proposicao na Camara: {RESET}").strip()
        if not prop_id:
            return

        print(f"\n  {CYAN}Buscando tramitacao...{RESET}\n")
        tramitacoes = await fetcher.buscar_tramitacoes(prop_id)

        if not tramitacoes:
            print(f"  {YELLOW}Nenhuma tramitacao encontrada.{RESET}")
            return

        for t in tramitacoes[-15:]:  # ultimas 15
            data_str = t.data.strftime("%d/%m/%Y %H:%M") if t.data else "---"
            orgao = t.orgao or ""
            print(f"  {CYAN}{data_str}{RESET} [{orgao}]")
            print(f"    {t.descricao}")
            if t.despacho:
                print(f"    {GRAY}Despacho: {t.despacho[:150]}{RESET}")
            print()

        print(f"  {GREEN}Total: {len(tramitacoes)} tramitacoes (mostrando ultimas 15){RESET}")
    finally:
        await fetcher.close()


async def main():
    print(BANNER)

    # Inicializar o motor de scoring
    scoring = ScoringEngine()
    print(f"  {GREEN}Motor de scoring carregado com sucesso!{RESET}")
    print(f"  {GRAY}  Palavras primarias: {len(scoring.primarias)}{RESET}")
    print(f"  {GRAY}  Palavras secundarias: {len(scoring.secundarias)}{RESET}")
    print(f"  {GRAY}  Temas monitorados: {len(scoring.temas_monitorados)}{RESET}")
    print(f"  {GRAY}  Termos de exclusao: {len(scoring.exclusao)}{RESET}")

    while True:
        print(MENU)
        escolha = input(f"  {BOLD}Escolha uma opcao: {RESET}").strip()

        try:
            if escolha == "1":
                await buscar_camara_recentes(scoring)
            elif escolha == "2":
                await buscar_camara_periodo(scoring)
            elif escolha == "3":
                await buscar_senado_recentes(scoring)
            elif escolha == "4":
                await buscar_camara_keyword(scoring)
            elif escolha == "5":
                await varredura_completa(scoring)
            elif escolha == "6":
                await listar_deputados()
            elif escolha == "7":
                await listar_senadores()
            elif escolha == "8":
                await detalhar_proposicao_camara(scoring)
            elif escolha == "9":
                await ver_tramitacao_camara()
            elif escolha == "0":
                print(f"\n  {CYAN}Ate a proxima! Vigilia Abrasel encerrada.{RESET}\n")
                break
            else:
                print(f"  {RED}Opcao invalida!{RESET}")
        except KeyboardInterrupt:
            print(f"\n\n  {YELLOW}Operacao cancelada pelo usuario.{RESET}")
        except Exception as e:
            logger.error(f"Erro: {e}")
            print(f"\n  {RED}Erro: {e}{RESET}")

        input(f"\n  {GRAY}Pressione ENTER para continuar...{RESET}")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
