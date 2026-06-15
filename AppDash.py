import streamlit as st
import gspread
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from google.oauth2.service_account import Credentials
from sklearn.linear_model import LinearRegression

# ── Configuração da página ──────────────────────────────────────────────────
st.set_page_config(page_title="Volumetria LMG-19", page_icon="📦", layout="wide")

st.title("📦 Volumetria Extrema — LMG-19")

# ── Autenticação Google Sheets ──────────────────────────────────────────────
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

def get_credentials():
    import os
    if os.path.exists("credentials.json"):
        return Credentials.from_service_account_file("credentials.json", scopes=SCOPES)
    return Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]),
        scopes=SCOPES
    )

@st.cache_data(ttl=300)
def carregar_dados():
    creds = get_credentials()
    client = gspread.authorize(creds)
    sheet = client.open("[SPX DI | Last Mile] Base Volumetria Extrema- LMG-19").sheet1
    dados = sheet.get_all_records()
    df = pd.DataFrame(dados)
    df["data"] = pd.to_datetime(df["data"])
    for col in ["qtd_received","qtd_delivering","qtd_delivered","qtd_at_delivering","qtd_outbounded"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    return df

with st.spinner("Carregando dados..."):
    df = carregar_dados()

# ── Filtros globais ─────────────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ Filtros")
    process_types = ["Todos"] + sorted(df["process_type"].dropna().unique().tolist())
    filtro_process = st.selectbox("Tipo de processo", process_types)
    granularidade = st.selectbox("Granularidade", ["Anual", "Mensal", "Semanal", "Diário"])

    st.markdown("---")
    st.markdown("**📅 Período**")
    data_min = df["data"].min().date()
    data_max = df["data"].max().date()
    data_inicio = st.date_input("Data início", value=data_min, min_value=data_min, max_value=data_max)
    data_fim    = st.date_input("Data fim",    value=data_max, min_value=data_min, max_value=data_max)

    st.markdown("---")
    st.warning(
        "⚠️ **Atualização dos dados**\n\n"
        "A base é atualizada até **M-1** (mês anterior). "
        "Os dados do mês corrente ainda não estão disponíveis."
    )

if filtro_process != "Todos":
    df = df[df["process_type"] == filtro_process]

# ── Filtro de período ───────────────────────────────────────────────────────
import datetime
df = df[(df["data"].dt.date >= data_inicio) & (df["data"].dt.date <= data_fim)]
if df.empty:
    st.error("⚠️ Nenhum dado encontrado para o período selecionado.")
    st.stop()

# ── Agrupamento temporal ────────────────────────────────────────────────────
if granularidade == "Anual":
    df["periodo"] = df["data"].dt.year.astype(str)
elif granularidade == "Mensal":
    df["periodo"] = df["data"].dt.to_period("M").astype(str)
elif granularidade == "Semanal":
    df["periodo"] = df["data"].dt.to_period("W").astype(str)
else:
    df["periodo"] = df["data"].dt.strftime("%Y-%m-%d")

df_agg = df.groupby("periodo")[["qtd_received","qtd_delivering","qtd_delivered","qtd_at_delivering"]].sum().reset_index()
df_agg = df_agg.sort_values("periodo")
df_agg["crescimento_%"] = df_agg["qtd_received"].pct_change() * 100
df_agg["taxa_entrega_%"] = (df_agg["qtd_delivered"] / df_agg["qtd_received"].replace(0, pd.NA) * 100).round(1)
df_agg["media_movel"] = df_agg["qtd_received"].rolling(3, min_periods=1).mean()

# ── KPIs ────────────────────────────────────────────────────────────────────
st.markdown("---")
k1, k2, k3, k4, k5 = st.columns(5)
total        = int(df_agg["qtd_received"].sum())
media_p      = int(df_agg["qtd_received"].mean())
ultimo       = int(df_agg["qtd_received"].iloc[-1])
cresc_ultimo = df_agg["crescimento_%"].iloc[-1]
taxa_media   = df_agg["taxa_entrega_%"].mean()

k1.metric("Total recebido",          f"{total:,}".replace(",", "."))
k2.metric("Média por período",       f"{media_p:,}".replace(",", "."))
k3.metric("Último período",          f"{ultimo:,}".replace(",", "."))
k4.metric("Crescimento último per.", f"{cresc_ultimo:.1f}%", delta=f"{cresc_ultimo:.1f}%")
k5.metric("Taxa entrega média",      f"{taxa_media:.1f}%")
st.markdown("---")

# ════════════════════════════════════════════════════════════════════════════
# ABA 1 — Análise Temporal
# ════════════════════════════════════════════════════════════════════════════
tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs(["📈 Temporal", "🚚 Funil Logístico", "📅 Sazonalidade", "⚠️ Anomalias", "🏆 Recordes", "📉 Projeção", "📖 Legenda"])

with tab1:
    st.subheader("Volume Recebido + Média Móvel")
    fig_vol = go.Figure()
    fig_vol.add_trace(go.Bar(
        x=df_agg["periodo"], y=df_agg["qtd_received"],
        name="qtd_received", marker_color="#1f77b4", opacity=0.85
    ))
    # Média móvel só faz sentido com mais de 1 ponto
    if len(df_agg) > 1 and granularidade != "Anual":
        fig_vol.add_trace(go.Scatter(
            x=df_agg["periodo"], y=df_agg["media_movel"],
            name="Média móvel (3p)", line=dict(color="orange", width=2, dash="dash")
        ))
    fig_vol.update_layout(hovermode="x unified", height=380,
                          legend=dict(orientation="h", yanchor="bottom", y=1.02))
    st.plotly_chart(fig_vol, use_container_width=True)

    st.subheader("Taxa de Crescimento (%) período a período")
    cores = ["#d62728" if v < 0 else "#2ca02c" for v in df_agg["crescimento_%"].fillna(0)]
    fig_cresc = go.Figure()
    fig_cresc.add_trace(go.Bar(
        x=df_agg["periodo"], y=df_agg["crescimento_%"],
        marker_color=cores,
        text=df_agg["crescimento_%"].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else ""),
        textposition="outside"
    ))
    fig_cresc.add_hline(y=0, line_color="gray", line_dash="dot")
    fig_cresc.update_layout(height=360)
    st.plotly_chart(fig_cresc, use_container_width=True)

    st.subheader("Taxa de Entrega (%) por período")
    fig_taxa = go.Figure()
    fig_taxa.add_trace(go.Scatter(
        x=df_agg["periodo"], y=df_agg["taxa_entrega_%"],
        mode="lines+markers", line=dict(color="#17becf", width=2),
        fill="tozeroy", fillcolor="rgba(23,190,207,0.1)"
    ))
    fig_taxa.add_hline(y=95, line_color="green", line_dash="dash",
                       annotation_text="Meta 95%", annotation_position="bottom right")
    fig_taxa.update_layout(yaxis_title="Taxa Entrega (%)", height=350)
    st.plotly_chart(fig_taxa, use_container_width=True)

    with st.expander("📋 Ver tabela"):
        st.dataframe(df_agg[["periodo","qtd_received","crescimento_%","taxa_entrega_%"]].rename(columns={
            "periodo":"Período","qtd_received":"Recebido",
            "crescimento_%":"Crescimento (%)","taxa_entrega_%":"Taxa Entrega (%)"
        }), use_container_width=True, hide_index=True)

# ════════════════════════════════════════════════════════════════════════════
# ABA 2 — Funil Logístico
# ════════════════════════════════════════════════════════════════════════════
with tab2:
    st.subheader("Funil Logístico — visão geral")

    totais = {
        "Recebido (qtd_received)":   int(df["qtd_received"].sum()),
        "Expedido (qtd_delivering)": int(df["qtd_delivering"].sum()),
        "Entregue (qtd_delivered)":  int(df["qtd_delivered"].sum()),
    }

    fig_funil = go.Figure(go.Funnel(
        y=list(totais.keys()),
        x=list(totais.values()),
        textinfo="value+percent initial",
        marker_color=["#1f77b4","#ff7f0e","#2ca02c"]
    ))
    fig_funil.update_layout(height=420)
    st.plotly_chart(fig_funil, use_container_width=True)

    st.subheader("Rotas Expedidas por Período")
    st.caption("ℹ️ `qtd_at_delivering` representa o número de rotas expedidas no dia, não volume de pacotes.")
    fig_rotas = go.Figure()
    fig_rotas.add_trace(go.Bar(
        x=df_agg["periodo"], y=df_agg["qtd_at_delivering"],
        marker_color="#ff7f0e", opacity=0.85, name="Rotas expedidas"
    ))
    media_rotas = df_agg["qtd_at_delivering"].mean()
    fig_rotas.add_hline(y=media_rotas, line_dash="dash", line_color="gray",
                        annotation_text=f"Média: {media_rotas:.0f} rotas",
                        annotation_position="bottom right")
    fig_rotas.update_layout(yaxis_title="Nº de Rotas", height=360, hovermode="x unified")
    st.plotly_chart(fig_rotas, use_container_width=True)

# ════════════════════════════════════════════════════════════════════════════
# ABA 3 — Sazonalidade
# ════════════════════════════════════════════════════════════════════════════
with tab3:
    col_s1, col_s2 = st.columns(2)

    dias_ordem = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
    dias_pt    = ["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"]
    df["dia_semana"] = df["data"].dt.day_name()
    df_dia = df.groupby("dia_semana")["qtd_received"].sum().reindex(dias_ordem).reset_index()
    df_dia["dia_pt"] = dias_pt

    with col_s1:
        st.subheader("Volume por dia da semana")
        fig_dia = px.bar(df_dia, x="dia_pt", y="qtd_received",
                         color="qtd_received", color_continuous_scale="Blues",
                         labels={"dia_pt":"Dia","qtd_received":"Qtd Recebida"})
        fig_dia.update_layout(height=380, showlegend=False, coloraxis_showscale=False)
        st.plotly_chart(fig_dia, use_container_width=True)

    df["mes"] = df["data"].dt.month
    df["ano"] = df["data"].dt.year

    df_yoy = df.groupby(["ano","mes"])["qtd_received"].sum().reset_index()
    df_yoy = df_yoy[df_yoy["ano"].isin([2024, 2025, 2026])]

    with col_s2:
        st.subheader("Comparativo YoY (mesmo mês)")
        fig_yoy = px.line(df_yoy, x="mes", y="qtd_received", color="ano",
                          markers=True,
                          labels={"mes":"Mês","qtd_received":"Qtd Recebida","ano":"Ano"},
                          color_discrete_sequence=["#aec7e8","#1f77b4","#ff7f0e"])
        fig_yoy.update_xaxes(tickmode="array", tickvals=list(range(1,13)),
                             ticktext=["Jan","Fev","Mar","Abr","Mai","Jun",
                                       "Jul","Ago","Set","Out","Nov","Dez"])
        fig_yoy.update_layout(height=380, hovermode="x unified")
        st.plotly_chart(fig_yoy, use_container_width=True)

# ════════════════════════════════════════════════════════════════════════════
# ABA 4 — Anomalias
# ════════════════════════════════════════════════════════════════════════════
with tab4:
    st.subheader("Detecção de Anomalias (± 2 desvios padrão)")

    df_daily = df.groupby("data")["qtd_received"].sum().reset_index()
    media_d  = df_daily["qtd_received"].mean()
    std_d    = df_daily["qtd_received"].std()
    df_daily["upper"] = media_d + 2 * std_d
    df_daily["lower"] = max(media_d - 2 * std_d, 0)
    df_daily["anomalia"] = (df_daily["qtd_received"] > df_daily["upper"]) | \
                           (df_daily["qtd_received"] < df_daily["lower"])

    fig_anom = go.Figure()
    fig_anom.add_trace(go.Scatter(
        x=df_daily["data"], y=df_daily["upper"],
        line=dict(color="rgba(214,39,40,0.4)", dash="dash"),
        name="Limite superior", showlegend=True
    ))
    fig_anom.add_trace(go.Scatter(
        x=df_daily["data"], y=df_daily["lower"],
        line=dict(color="rgba(214,39,40,0.4)", dash="dash"),
        fill="tonexty", fillcolor="rgba(214,39,40,0.05)",
        name="Limite inferior", showlegend=True
    ))
    fig_anom.add_trace(go.Scatter(
        x=df_daily["data"], y=df_daily["qtd_received"],
        mode="lines", line=dict(color="#1f77b4", width=1.5),
        name="Volume diário"
    ))
    df_out = df_daily[df_daily["anomalia"]]
    fig_anom.add_trace(go.Scatter(
        x=df_out["data"], y=df_out["qtd_received"],
        mode="markers", marker=dict(color="red", size=9, symbol="x"),
        name="Anomalia"
    ))
    fig_anom.update_layout(height=420, hovermode="x unified")
    st.plotly_chart(fig_anom, use_container_width=True)

    n_anom = df_daily["anomalia"].sum()
    st.info(f"🔍 Foram identificados **{n_anom} dias** fora do intervalo normal.")

    with st.expander("📋 Ver dias com anomalia"):
        st.dataframe(
            df_out[["data","qtd_received"]].rename(
                columns={"data":"Data","qtd_received":"Qtd Recebida"}
            ).sort_values("Qtd Recebida", ascending=False),
            use_container_width=True, hide_index=True
        )

# ════════════════════════════════════════════════════════════════════════════
with tab5:
    st.subheader("🏆 Recordes Históricos")
    st.caption("Rankings de dias e meses com maior e menor volumetria da base.")

    df_daily_rec = df.groupby("data")[["qtd_received","qtd_at_delivering"]].sum().reset_index()
    df_mes_rec   = df.groupby(df["data"].dt.to_period("M").astype(str))[["qtd_received","qtd_at_delivering"]].sum().reset_index()
    df_mes_rec.rename(columns={"data":"mes"}, inplace=True)

    # ── Recordes de Pacotes Recebidos ────────────────────────────────────────
    st.markdown("### 📦 Pacotes Recebidos")
    col_r1, col_r2 = st.columns(2)

    with col_r1:
        st.markdown("#### 🥇 Top 5 Dias — Maior Volume")
        top_dias = df_daily_rec.nlargest(5, "qtd_received")[["data","qtd_received"]].reset_index(drop=True)
        top_dias.index += 1
        top_dias["data"] = top_dias["data"].dt.strftime("%d/%m/%Y")
        top_dias["qtd_received"] = top_dias["qtd_received"].apply(lambda x: f"{int(x):,}".replace(",","."))
        top_dias.columns = ["Data", "Qtd Recebida"]
        # Medalhas
        medalhas = ["🥇", "🥈", "🥉", "4º", "5º"]
        top_dias.insert(0, "", medalhas)
        st.dataframe(top_dias, use_container_width=True, hide_index=True)

    with col_r2:
        st.markdown("#### 📉 Top 5 Dias — Menor Volume")
        bot_dias = df_daily_rec[df_daily_rec["qtd_received"] > 0].nsmallest(5, "qtd_received")[["data","qtd_received"]].reset_index(drop=True)
        bot_dias["data"] = bot_dias["data"].dt.strftime("%d/%m/%Y")
        bot_dias["qtd_received"] = bot_dias["qtd_received"].apply(lambda x: f"{int(x):,}".replace(",","."))
        bot_dias.columns = ["Data", "Qtd Recebida"]
        posicoes = ["1º menor", "2º menor", "3º menor", "4º menor", "5º menor"]
        bot_dias.insert(0, "", posicoes)
        st.dataframe(bot_dias, use_container_width=True, hide_index=True)

    st.markdown("---")
    col_r3, col_r4 = st.columns(2)

    with col_r3:
        st.markdown("#### 🥇 Top 3 Meses — Maior Volume")
        top_mes = df_mes_rec.nlargest(3, "qtd_received")[["mes","qtd_received"]].reset_index(drop=True)
        top_mes["qtd_received"] = top_mes["qtd_received"].apply(lambda x: f"{int(x):,}".replace(",","."))
        top_mes.columns = ["Mês", "Qtd Recebida"]
        medalhas_mes = ["🥇", "🥈", "🥉"]
        top_mes.insert(0, "", medalhas_mes)
        st.dataframe(top_mes, use_container_width=True, hide_index=True)

    with col_r4:
        st.markdown("#### 📉 Top 3 Meses — Menor Volume")
        bot_mes = df_mes_rec.nsmallest(3, "qtd_received")[["mes","qtd_received"]].reset_index(drop=True)
        bot_mes["qtd_received"] = bot_mes["qtd_received"].apply(lambda x: f"{int(x):,}".replace(",","."))
        bot_mes.columns = ["Mês", "Qtd Recebida"]
        posicoes_mes = ["1º menor", "2º menor", "3º menor"]
        bot_mes.insert(0, "", posicoes_mes)
        st.dataframe(bot_mes, use_container_width=True, hide_index=True)

    st.divider()

    # ── Recordes de Rotas ────────────────────────────────────────────────────
    st.markdown("### 🚚 Rotas Expedidas")
    col_r5, col_r6 = st.columns(2)

    with col_r5:
        st.markdown("#### 🥇 Top 5 Dias — Mais Rotas")
        top_rotas = df_daily_rec.nlargest(5, "qtd_at_delivering")[["data","qtd_at_delivering"]].reset_index(drop=True)
        top_rotas["data"] = top_rotas["data"].dt.strftime("%d/%m/%Y")
        top_rotas["qtd_at_delivering"] = top_rotas["qtd_at_delivering"].apply(lambda x: f"{int(x):,}".replace(",","."))
        top_rotas.columns = ["Data", "Rotas"]
        top_rotas.insert(0, "", ["🥇", "🥈", "🥉", "4º", "5º"])
        st.dataframe(top_rotas, use_container_width=True, hide_index=True)

    with col_r6:
        st.markdown("#### 📉 Top 5 Dias — Menos Rotas")
        bot_rotas = df_daily_rec[df_daily_rec["qtd_at_delivering"] > 0].nsmallest(5, "qtd_at_delivering")[["data","qtd_at_delivering"]].reset_index(drop=True)
        bot_rotas["data"] = bot_rotas["data"].dt.strftime("%d/%m/%Y")
        bot_rotas["qtd_at_delivering"] = bot_rotas["qtd_at_delivering"].apply(lambda x: f"{int(x):,}".replace(",","."))
        bot_rotas.columns = ["Data", "Rotas"]
        bot_rotas.insert(0, "", ["1º menor","2º menor","3º menor","4º menor","5º menor"])
        st.dataframe(bot_rotas, use_container_width=True, hide_index=True)

    st.divider()

    # ── Gráfico Top 10 dias ──────────────────────────────────────────────────
    st.markdown("### 📊 Visualização — Top 10 Dias por Volume Recebido")
    top10 = df_daily_rec.nlargest(10, "qtd_received").sort_values("qtd_received")
    top10["data_str"] = top10["data"].dt.strftime("%d/%m/%Y")

    fig_rec = go.Figure()
    fig_rec.add_trace(go.Bar(
        x=top10["qtd_received"],
        y=top10["data_str"],
        orientation="h",
        marker_color="#EE4D2D",
        text=top10["qtd_received"].apply(lambda x: f"{int(x):,}".replace(",",".")),
        textposition="outside"
    ))
    fig_rec.update_layout(
        xaxis_title="Qtd Recebida",
        yaxis_title="Data",
        height=420,
        margin=dict(l=20, r=80)
    )
    st.plotly_chart(fig_rec, use_container_width=True)
# ABA 7 — Legenda
# ════════════════════════════════════════════════════════════════════════════
with tab7:
    st.subheader("📖 Dicionário de Indicadores")
    st.caption("Descrição completa de todos os indicadores e métricas utilizados no dashboard.")

    # ── KPIs ────────────────────────────────────────────────────────────────
    st.markdown("### 🔢 KPIs — Cartões de Resumo")

    kpis = [
        ("Total Recebido", "qtd_received", "Soma total de pacotes recebidos no período filtrado.", "SUM(qtd_received)"),
        ("Média por Período", "qtd_received", "Média de pacotes recebidos por período (mês, semana, dia ou ano), conforme granularidade selecionada.", "MEAN(qtd_received por período)"),
        ("Último Período", "qtd_received", "Volume total recebido no período mais recente da base de dados.", "qtd_received do último período"),
        ("Crescimento Último Per.", "qtd_received", "Variação percentual entre o último e o penúltimo período. Verde = crescimento, vermelho = queda.", "(período atual - período anterior) / período anterior × 100"),
        ("Taxa Entrega Média", "qtd_delivered / qtd_received", "Percentual médio de pacotes entregues em relação aos recebidos. Calculado sobre o total acumulado para evitar distorção por períodos com baixo volume.", "SUM(qtd_delivered) / SUM(qtd_received) × 100"),
    ]

    for nome, coluna, descricao, formula in kpis:
        with st.expander(f"**{nome}**"):
            col_a, col_b = st.columns([2, 1])
            with col_a:
                st.markdown(f"**📝 Descrição:** {descricao}")
                st.markdown(f"**📊 Coluna(s):** `{coluna}`")
            with col_b:
                st.code(formula, language="python")

    st.divider()

    # ── Aba Temporal ─────────────────────────────────────────────────────────
    st.markdown("### 📈 Aba Temporal")

    temporais = [
        (
            "Volume Recebido + Média Móvel (3p)",
            "qtd_received",
            "Barras representam o total de pacotes recebidos por período. A linha laranja (média móvel) suaviza variações bruscas calculando a média dos 3 períodos consecutivos, revelando a tendência real do volume.",
            "rolling(3).mean(qtd_received)"
        ),
        (
            "Taxa de Crescimento (%) período a período",
            "qtd_received",
            "Variação percentual entre cada período e o anterior. Barras verdes indicam crescimento, vermelhas indicam queda. O primeiro período sempre fica sem valor pois não há período anterior para comparar.",
            "pct_change(qtd_received) × 100"
        ),
        (
            "Taxa de Entrega (%) por período",
            "qtd_delivered / qtd_received",
            "Percentual de pacotes entregues em relação aos recebidos em cada período. A linha verde tracejada marca a meta de 95%. Valores acima de 100% podem ocorrer pois a entrega considera o último bipe, que pode ser registrado no dia seguinte ao recebimento.",
            "(qtd_delivered / qtd_received) × 100"
        ),
    ]

    for nome, coluna, descricao, formula in temporais:
        with st.expander(f"**{nome}**"):
            col_a, col_b = st.columns([2, 1])
            with col_a:
                st.markdown(f"**📝 Descrição:** {descricao}")
                st.markdown(f"**📊 Coluna(s):** `{coluna}`")
            with col_b:
                st.code(formula, language="python")

    st.divider()

    # ── Aba Funil ─────────────────────────────────────────────────────────────
    st.markdown("### 🚚 Aba Funil Logístico")

    funil = [
        (
            "Funil Logístico",
            "qtd_received, qtd_delivering, qtd_delivered",
            "Visualiza as três etapas do fluxo de pacotes: Recebido → Expedido → Entregue. O percentual exibido em cada etapa é calculado em relação ao total recebido, mostrando onde há perda no processo.",
            "SUM por etapa / SUM(qtd_received) × 100"
        ),
        (
            "Rotas Expedidas por Período",
            "qtd_at_delivering",
            "Número de rotas expedidas por período. Atenção: esta coluna representa quantidade de rotas (unidade de rota), não volume de pacotes. A linha tracejada indica a média histórica.",
            "SUM(qtd_at_delivering) por período"
        ),
    ]

    for nome, coluna, descricao, formula in funil:
        with st.expander(f"**{nome}**"):
            col_a, col_b = st.columns([2, 1])
            with col_a:
                st.markdown(f"**📝 Descrição:** {descricao}")
                st.markdown(f"**📊 Coluna(s):** `{coluna}`")
            with col_b:
                st.code(formula, language="python")

    st.divider()

    # ── Aba Sazonalidade ──────────────────────────────────────────────────────
    st.markdown("### 📅 Aba Sazonalidade")

    sazon = [
        (
            "Volume por Dia da Semana",
            "qtd_received",
            "Soma total de pacotes recebidos agrupados por dia da semana em todo o histórico. Permite identificar quais dias têm maior concentração de recebimento.",
            "SUM(qtd_received) GROUP BY dia_semana"
        ),
        (
            "Comparativo YoY (Ano a Ano)",
            "qtd_received",
            "Compara o volume recebido no mesmo mês entre diferentes anos (2024, 2025, 2026). Permite identificar sazonalidade e evolução do negócio mês a mês ao longo dos anos.",
            "SUM(qtd_received) GROUP BY ano, mês"
        ),
    ]

    for nome, coluna, descricao, formula in sazon:
        with st.expander(f"**{nome}**"):
            col_a, col_b = st.columns([2, 1])
            with col_a:
                st.markdown(f"**📝 Descrição:** {descricao}")
                st.markdown(f"**📊 Coluna(s):** `{coluna}`")
            with col_b:
                st.code(formula, language="python")

    st.divider()

    # ── Aba Anomalias ─────────────────────────────────────────────────────────
    st.markdown("### ⚠️ Aba Anomalias")

    with st.expander("**Detecção de Anomalias (± 2 desvios padrão)**"):
        col_a, col_b = st.columns([2, 1])
        with col_a:
            st.markdown("**📝 Descrição:** Identifica dias com volume atipicamente alto ou baixo em relação ao histórico. O intervalo normal é definido como média ± 2 desvios padrão. Dias fora desse intervalo são marcados com ✕ vermelho e listados na tabela.")
            st.markdown("**📊 Coluna(s):** `qtd_received`")
        with col_b:
            st.code("limite_superior = mean + 2 × std\nlimite_inferior = max(mean - 2 × std, 0)\nanomalia = fora do intervalo", language="python")

    st.divider()


    st.divider()

    # ── Aba Projeção ──────────────────────────────────────────────────────────
    st.markdown("### 📉 Aba Projeção")

    projecoes_leg = [
        (
            "📐 Regressão Linear",
            "qtd_received (série mensal)",
            "Ajusta uma linha reta ao histórico mensal e projeta o próximo ponto. Quanto maior o R² (0 a 1), melhor o ajuste da linha aos dados. Ignora sazonalidade mas capta bem tendências de crescimento constante.",
            "y = a × índice_mês + b"
        ),
        (
            "📊 Média Móvel (3m)",
            "qtd_received (últimos 3 meses)",
            "Calcula a média simples dos 3 meses mais recentes como estimativa do próximo. Funciona bem quando o volume é estável, mas subestima em períodos de crescimento acelerado.",
            "MEAN(mês-1, mês-2, mês-3)"
        ),
        (
            "📈 Crescimento Médio Histórico",
            "qtd_received (série mensal)",
            "Calcula a variação percentual média entre todos os meses consecutivos e aplica ao último mês. Tende a superestimar quando há meses atípicos no histórico.",
            "último_mês × (1 + média(pct_change))"
        ),
        (
            "📅 Sazonalidade YoY",
            "qtd_received (mesmo mês ano anterior)",
            "Usa o fator de crescimento entre o mesmo mês do ano anterior e o mês imediatamente anterior a ele, aplicando ao último mês disponível. Captura padrões sazonais recorrentes.",
            "último_mês × (mesmo_mês_ano_ant / mês_ant_ano_ant)"
        ),
        (
            "🎯 Consenso (média)",
            "Todas as metodologias",
            "Média aritmética das 4 projeções acima. Por combinar diferentes abordagens, tende a ser mais equilibrada e robusta do que qualquer método isolado.",
            "(Linear + MM3 + Cresc. + Sazonal) / 4"
        ),
    ]

    for nome, coluna, descricao, formula in projecoes_leg:
        with st.expander(f"**{nome}**"):
            col_a, col_b = st.columns([2, 1])
            with col_a:
                st.markdown(f"**📝 Descrição:** {descricao}")
                st.markdown(f"**📊 Coluna(s):** `{coluna}`")
            with col_b:
                st.code(formula, language="python")

    # ── Filtros ───────────────────────────────────────────────────────────────
    st.markdown("### ⚙️ Filtros")
    col1, col2 = st.columns(2)
    with col1:
        st.info("**Tipo de Processo**\n\n`Forward` — fluxo normal de entrega ao cliente.\n\n`Revamp` — reentrega ou retorno de pacotes.\n\n`Todos` — considera ambos os tipos somados.")
    with col2:
        st.info("**Granularidade**\n\nDefine como os dados são agrupados no eixo X dos gráficos.\n\n`Anual` → por ano | `Mensal` → por mês | `Semanal` → por semana | `Diário` → por dia")

# ════════════════════════════════════════════════════════════════════════════

# ════════════════════════════════════════════════════════════════════════════
# ABA 6 — Projeção
# ════════════════════════════════════════════════════════════════════════════
with tab6:
    st.subheader("📉 Projeção para o Próximo Mês")
    st.caption("Estimativas baseadas em regressão linear, média móvel e crescimento histórico médio.")

    # ── Preparar série mensal completa (sem filtro de período) ───────────────
    @st.cache_data(ttl=300)
    def dados_mensais_completos():
        _creds = get_credentials()
        _client = gspread.authorize(_creds)
        _sheet = _client.open("[SPX DI | Last Mile] Base Volumetria Extrema- LMG-19").sheet1
        _dados = _sheet.get_all_records()
        _df = pd.DataFrame(_dados)
        _df["data"] = pd.to_datetime(_df["data"])
        _df["qtd_received"] = pd.to_numeric(_df["qtd_received"], errors="coerce").fillna(0)
        _df["mes"] = _df["data"].dt.to_period("M")
        _df_m = _df.groupby("mes")["qtd_received"].sum().reset_index()
        _df_m["mes_str"] = _df_m["mes"].astype(str)
        _df_m["idx"] = range(len(_df_m))
        _df_m["mes_num"] = _df_m["mes"].dt.month
        return _df_m

    df_m = dados_mensais_completos()

    # Excluir primeiro mês (Ago/24 incompleto - base baixa distorce)
    df_m = df_m[df_m["idx"] > 0].reset_index(drop=True)
    df_m["idx"] = range(len(df_m))

    # ── Cálculo das projeções ────────────────────────────────────────────────
    import calendar
    from datetime import date

    ultimo_mes   = df_m["mes"].iloc[-1]
    proximo_mes  = (ultimo_mes + 1)
    proximo_nome = proximo_mes.strftime("%b/%Y")

    # 1. Regressão Linear
    X = df_m[["idx"]].values
    y = df_m["qtd_received"].values
    reg = LinearRegression().fit(X, y)
    proj_linear = max(int(reg.predict([[len(df_m)]])[0]), 0)
    r2 = reg.score(X, y)

    # 2. Média Móvel 3 meses
    proj_mm3 = int(df_m["qtd_received"].tail(3).mean())

    # 3. Crescimento médio histórico
    cresc_medio = df_m["qtd_received"].pct_change().dropna().mean()
    proj_cresc  = int(df_m["qtd_received"].iloc[-1] * (1 + cresc_medio))

    # 4. Sazonalidade YoY — mesmo mês ano anterior
    proximo_mes_num = proximo_mes.month
    hist_mesmo_mes  = df_m[df_m["mes_num"] == proximo_mes_num]["qtd_received"]
    if len(hist_mesmo_mes) >= 1:
        fator_sazonal = hist_mesmo_mes.iloc[-1] / df_m[df_m["mes_num"] == ultimo_mes.month]["qtd_received"].iloc[-2] if len(df_m[df_m["mes_num"] == ultimo_mes.month]) >= 2 else 1.0
        proj_sazonal  = int(df_m["qtd_received"].iloc[-1] * fator_sazonal)
    else:
        proj_sazonal = proj_linear

    # Consenso: média das 4 projeções
    proj_consenso = int((proj_linear + proj_mm3 + proj_cresc + proj_sazonal) / 4)
    ultimo_valor  = int(df_m["qtd_received"].iloc[-1])
    delta_consenso = (proj_consenso - ultimo_valor) / ultimo_valor * 100

    # ── KPIs das projeções ───────────────────────────────────────────────────
    st.markdown(f"### Estimativas para **{proximo_nome}**")
    st.markdown("---")

    p1, p2, p3, p4, p5 = st.columns(5)
    p1.metric("📐 Regressão Linear",     f"{proj_linear:,}".replace(",","."),   help=f"R² = {r2:.2f} — quanto maior, melhor o ajuste")
    p2.metric("📊 Média Móvel (3m)",     f"{proj_mm3:,}".replace(",","."),      help="Média dos últimos 3 meses")
    p3.metric("📈 Cresc. Médio Hist.",   f"{proj_cresc:,}".replace(",","."),    help=f"Crescimento médio histórico: {cresc_medio*100:.1f}%/mês")
    p4.metric("📅 Sazonalidade YoY",     f"{proj_sazonal:,}".replace(",","."), help="Baseado no mesmo mês do ano anterior")
    p5.metric("🎯 Consenso (média)",     f"{proj_consenso:,}".replace(",","."),
              delta=f"{delta_consenso:+.1f}% vs mês anterior")

    st.markdown("---")

    # ── Gráfico histórico + projeções ────────────────────────────────────────
    st.subheader("Histórico + Projeções")

    fig_proj = go.Figure()

    # Histórico
    fig_proj.add_trace(go.Scatter(
        x=df_m["mes_str"], y=df_m["qtd_received"],
        mode="lines+markers", name="Histórico",
        line=dict(color="#1f77b4", width=2),
        marker=dict(size=6)
    ))

    # Linha de tendência linear estendida
    x_trend = list(range(len(df_m) + 1))
    y_trend = [int(reg.predict([[i]])[0]) for i in x_trend]
    meses_trend = list(df_m["mes_str"]) + [str(proximo_mes)]
    fig_proj.add_trace(go.Scatter(
        x=meses_trend, y=y_trend,
        mode="lines", name=f"Tendência Linear (R²={r2:.2f})",
        line=dict(color="gray", width=1, dash="dot")
    ))

    # Pontos das projeções
    projecoes = {
        "Regressão Linear": (proj_linear, "#9467bd"),
        "Média Móvel 3m":   (proj_mm3,    "#ff7f0e"),
        "Cresc. Médio":     (proj_cresc,  "#2ca02c"),
        "Sazonalidade":     (proj_sazonal,"#e377c2"),
        "🎯 Consenso":      (proj_consenso,"#d62728"),
    }

    for nome, (valor, cor) in projecoes.items():
        tamanho = 16 if "Consenso" in nome else 10
        fig_proj.add_trace(go.Scatter(
            x=[str(proximo_mes)], y=[valor],
            mode="markers+text",
            name=nome,
            marker=dict(color=cor, size=tamanho, symbol="diamond" if "Consenso" in nome else "circle"),
            text=[f"{valor:,}".replace(",",".")],
            textposition="top center",
            textfont=dict(size=10)
        ))

    fig_proj.update_layout(
        height=480,
        hovermode="x unified",
        xaxis_title="Mês",
        yaxis_title="Qtd Recebida",
        legend=dict(orientation="h", yanchor="bottom", y=1.02)
    )
    st.plotly_chart(fig_proj, use_container_width=True)

    # ── Tabela comparativa ───────────────────────────────────────────────────
    st.subheader("Comparativo das Projeções")
    df_proj_table = pd.DataFrame([
        {"Método": "📐 Regressão Linear",   "Projeção": f"{proj_linear:,}".replace(",","."),  "Variação vs Mês Anterior": f"{(proj_linear-ultimo_valor)/ultimo_valor*100:+.1f}%",  "Observação": f"R² = {r2:.2f}"},
        {"Método": "📊 Média Móvel (3m)",   "Projeção": f"{proj_mm3:,}".replace(",","."),     "Variação vs Mês Anterior": f"{(proj_mm3-ultimo_valor)/ultimo_valor*100:+.1f}%",     "Observação": "Média dos últimos 3 meses"},
        {"Método": "📈 Cresc. Médio Hist.", "Projeção": f"{proj_cresc:,}".replace(",","."),   "Variação vs Mês Anterior": f"{(proj_cresc-ultimo_valor)/ultimo_valor*100:+.1f}%",   "Observação": f"Cresc. médio: {cresc_medio*100:.1f}%/mês"},
        {"Método": "📅 Sazonalidade YoY",   "Projeção": f"{proj_sazonal:,}".replace(",","."), "Variação vs Mês Anterior": f"{(proj_sazonal-ultimo_valor)/ultimo_valor*100:+.1f}%", "Observação": f"Ref: {proximo_mes_num}/{ultimo_mes.year-1 if proximo_mes_num > ultimo_mes.month else ultimo_mes.year}"},
        {"Método": "🎯 Consenso (média)",   "Projeção": f"{proj_consenso:,}".replace(",","."), "Variação vs Mês Anterior": f"{delta_consenso:+.1f}%",                              "Observação": "Média das 4 projeções"},
    ])
    st.dataframe(df_proj_table, use_container_width=True, hide_index=True)

    st.info(
        "ℹ️ **Sobre as projeções:** São estimativas estatísticas baseadas no histórico disponível (~21 meses). "
        "Eventos sazonais, operacionais ou externos podem impactar o resultado real. "
        "O **Consenso** representa a média das 4 metodologias e tende a ser mais equilibrado."
    )