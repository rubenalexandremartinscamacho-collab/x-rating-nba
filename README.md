# X Rating NBA

Aplicação web em Streamlit para explorar rankings estatísticos baseados em tabelas públicas do Basketball-Reference.

## Estado desta versão

Esta é uma **primeira estrutura de protótipo**. Inclui:
- interface Streamlit;
- filtros básicos de época, equipa e minutos;
- recolha das tabelas `per_poss` e `totals` do Basketball-Reference;
- cálculo preliminar do X Rating;
- exportação CSV.

Ainda não inclui o ranking de carreira completo, a base histórica, a classificação de rookies nem a agregação validada de Regular Season + Playoffs. Esses elementos serão implementados e testados nas próximas versões. A estimativa de posses usada no protótipo é aproximada, porque deriva de PTS total / PTS por 100 posses arredondado.

## Fórmula

`X = PTS/100 + TRB/100 + AST/100 + STL/100 + BLK/100 - TOV/100`

## Publicar gratuitamente no Streamlit Community Cloud

1. Coloque estes ficheiros na raiz do repositório GitHub.
2. Aceda a https://share.streamlit.io/
3. Entre com GitHub e autorize o acesso ao repositório.
4. Escolha `x-rating-nba`, branch `main`, ficheiro `app.py`.
5. Carregue em Deploy.

O Streamlit Cloud instala as dependências indicadas em `requirements.txt`; não é necessário instalar Python no computador.

## Limitações de recolha

Basketball-Reference não disponibiliza uma API oficial pública e pode limitar recolhas automatizadas. O código usa cache na aplicação e intervalos entre pedidos. Se o site devolver HTTP 403/429, aguarde e tente novamente. Respeite os termos e limites do site.
