from datetime import date, datetime

import matplotlib.pyplot as plt
import pandas as pd
import requests
import seaborn as sns
import streamlit as st

GRIS = "#B9C3D1"
AZUL = "#1C4C9A"
CELESTE = "#56B4E9"
VENTANA_VOLATILIDAD = 30
MESES = [
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
]
SERIES = {
    "DGS10": "Tasa del Tesoro a 10 años",
    "DGS2": "Tasa del Tesoro a 2 años",
}
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"

sns.set_theme(style="whitegrid")
st.set_page_config(page_title="Tasas del Tesoro | FRED", layout="wide")

try:
    token_configurado = st.secrets["mi_token"]
except (FileNotFoundError, KeyError):
    token_configurado = ""

TOKEN = str(token_configurado).strip() if token_configurado else ""

st.title("Tasas del Tesoro de Estados Unidos")
st.caption(
    "Fuente: Federal Reserve Bank of St. Louis (FRED). "
    "Las tasas están expresadas en porcentaje."
)

if not TOKEN:
    st.error("Falta la llave de FRED. Configúrala para consultar las tasas.")
    st.markdown(
        "Solicita una llave gratuita en "
        "[FRED API Keys](https://fred.stlouisfed.org/docs/api/api_key.html). "
        "Guárdala localmente en `.streamlit/secrets.toml` y en Secrets de "
        "Streamlit Cloud con esta línea:\n\n"
        '`mi_token = "TU_LLAVE_DE_FRED"`'
    )
    st.stop()


def leer_observaciones(respuesta, serie_id):
    if not isinstance(respuesta, dict):
        raise ValueError("FRED devolvió una respuesta JSON inesperada.")

    observaciones = respuesta.get("observations")
    if not isinstance(observaciones, list):
        detalle = respuesta.get("error_message")
        if detalle:
            raise ValueError(f"FRED respondió: {detalle}")
        raise ValueError("La respuesta de FRED no contiene observaciones.")

    if not observaciones:
        return pd.DataFrame(columns=["Fecha", serie_id])

    tabla = pd.DataFrame(observaciones)
    if not {"date", "value"}.issubset(tabla.columns):
        raise ValueError("FRED devolvió observaciones con formato inesperado.")

    tabla["Fecha"] = pd.to_datetime(tabla["date"], errors="coerce")
    tabla[serie_id] = pd.to_numeric(tabla["value"], errors="coerce")
    return tabla.dropna(subset=["Fecha", serie_id])[["Fecha", serie_id]]


@st.cache_data(ttl=3600, show_spinner=False)
def consultar(inicio, fin, token):
    tablas = []
    for serie_id in SERIES:
        respuesta = requests.get(
            FRED_URL,
            params={
                "series_id": serie_id,
                "api_key": token,
                "file_type": "json",
                "observation_start": inicio,
                "observation_end": fin,
                "sort_order": "asc",
            },
            timeout=30,
        )

        if respuesta.status_code == 429:
            raise PermissionError(
                "FRED limitó temporalmente las consultas. Espera e inténtalo "
                "de nuevo."
            )
        if respuesta.status_code in (400, 401, 403):
            try:
                error_json = respuesta.json()
            except ValueError:
                error_json = {}
            detalle = (
                error_json.get("error_message", "")
                if isinstance(error_json, dict)
                else ""
            )
            mensaje = f"FRED rechazó la solicitud ({respuesta.status_code})."
            if detalle:
                mensaje = f"{mensaje} {detalle}"
            else:
                mensaje = f"{mensaje} Revisa que la llave sea válida."
            raise PermissionError(mensaje)

        respuesta.raise_for_status()
        try:
            contenido = respuesta.json()
        except ValueError as error:
            raise ValueError("FRED no devolvió JSON válido.") from error

        tablas.append(leer_observaciones(contenido, serie_id))

    datos = tablas[0].merge(tablas[1], on="Fecha", how="inner")
    datos = datos.dropna(subset=list(SERIES)).sort_values("Fecha")
    if len(datos) < 200:
        raise ValueError(
            f"Solo hay {len(datos)} fechas con ambas tasas en el rango. "
            "Amplía el intervalo hasta incluir al menos 200 observaciones."
        )

    datos["Diferencial"] = datos["DGS10"] - datos["DGS2"]
    datos["Anio"] = datos["Fecha"].dt.year
    datos["Mes"] = datos["Fecha"].dt.month
    datos["Mes nombre"] = datos["Mes"].map(lambda mes: MESES[mes - 1])
    return datos.reset_index(drop=True)


with st.sidebar:
    st.header("Filtros")
    inicio = st.date_input("Desde", date(2021, 1, 1))
    fin = st.date_input("Hasta", date.today())
    meses_elegidos = st.multiselect(
        "Meses incluidos",
        options=MESES,
        default=MESES,
    )
    suavizado = st.slider(
        "Ventana de suavizado (días)",
        min_value=1,
        max_value=90,
        value=VENTANA_VOLATILIDAD,
    )

if inicio >= fin:
    st.error("La fecha inicial debe ser anterior a la fecha final.")
    st.stop()
if not meses_elegidos:
    st.warning("Selecciona al menos un mes para mostrar datos.")
    st.stop()

with st.spinner("Consultando las tasas diarias en FRED..."):
    try:
        datos = consultar(str(inicio), str(fin), TOKEN)
    except PermissionError as error:
        st.error(str(error))
        st.stop()
    except ValueError as error:
        st.warning(str(error))
        st.stop()
    except requests.exceptions.RequestException as error:
        st.error(f"No se pudo conectar con FRED: {error}")
        st.stop()

numeros_meses = [MESES.index(mes) + 1 for mes in meses_elegidos]
filtrado = datos[datos["Mes"].isin(numeros_meses)].copy()
if filtrado.empty:
    st.warning("No hay datos para los meses y fechas seleccionados.")
    st.stop()

filtrado = filtrado.sort_values("Fecha").reset_index(drop=True)
primero = filtrado.iloc[0]
ultimo = filtrado.iloc[-1]
porcentaje_invertido = (filtrado["Diferencial"] < 0).mean() * 100

st.caption(
    f"Del {inicio:%d/%m/%Y} al {fin:%d/%m/%Y} · "
    f"actualizado {datetime.now():%d/%m/%Y %H:%M}"
)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Fechas con ambas tasas", f"{len(filtrado):,}")
c2.metric(
    "Tasa a 10 años más reciente",
    f"{ultimo['DGS10']:.2f}%",
    delta=f"{ultimo['DGS10'] - primero['DGS10']:+.2f} pp vs. inicio",
)
c3.metric(
    "Tasa a 2 años más reciente",
    f"{ultimo['DGS2']:.2f}%",
    delta=f"{ultimo['DGS2'] - primero['DGS2']:+.2f} pp vs. inicio",
)
c4.metric("Días con curva invertida", f"{porcentaje_invertido:.1f}%")

st.divider()
izquierda, derecha = st.columns(2)

with izquierda:
    st.subheader(
        f"La curva estuvo invertida en {porcentaje_invertido:.1f}% "
        "de las fechas"
    )
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.hist(filtrado["Diferencial"], bins=25, color=AZUL, alpha=0.9)
    ax.axvline(0, color=GRIS, linewidth=1.5, linestyle="--")
    ax.set_xlabel("Diferencial 10 años − 2 años (puntos porcentuales)")
    ax.set_ylabel("Número de fechas")
    st.pyplot(fig)
    plt.close(fig)

with derecha:
    promedios = (
        filtrado.groupby(["Mes", "Mes nombre"])[["DGS10", "DGS2"]]
        .mean()
        .reset_index()
        .sort_values("Mes")
    )
    meses_mayor = int((promedios["DGS10"] > promedios["DGS2"]).sum())
    st.subheader(
        f"La tasa a 10 años fue mayor en {meses_mayor} de "
        f"{len(promedios)} meses seleccionados"
    )
    fig, ax = plt.subplots(figsize=(7, 3.8))
    posiciones = range(len(promedios))
    ancho = 0.38
    ax.bar(
        [posicion - ancho / 2 for posicion in posiciones],
        promedios["DGS10"],
        width=ancho,
        color=AZUL,
        label="10 años",
    )
    ax.bar(
        [posicion + ancho / 2 for posicion in posiciones],
        promedios["DGS2"],
        width=ancho,
        color=CELESTE,
        label="2 años",
    )
    ax.set_xticks(list(posiciones))
    ax.set_xticklabels(promedios["Mes nombre"], rotation=35, ha="right")
    ax.set_xlabel("Mes del año")
    ax.set_ylabel("Tasa promedio (%)")
    ax.legend(frameon=False, title="Vencimiento")
    st.pyplot(fig)
    plt.close(fig)

abajo_izq, abajo_der = st.columns(2)

with abajo_izq:
    correlacion = filtrado["DGS10"].corr(filtrado["DGS2"])
    if pd.isna(correlacion):
        texto_relacion = "La relación entre las tasas no se pudo calcular"
    elif correlacion >= 0:
        texto_relacion = (
            f"Las tasas se mueven en la misma dirección "
            f"(r = {correlacion:.2f})"
        )
    else:
        texto_relacion = (
            f"Las tasas se mueven en direcciones opuestas "
            f"(r = {correlacion:.2f})"
        )
    st.subheader(texto_relacion)
    fig, ax = plt.subplots(figsize=(7, 3.8))
    sns.regplot(
        data=filtrado,
        x="DGS2",
        y="DGS10",
        ax=ax,
        color=AZUL,
        scatter_kws={"alpha": 0.45, "s": 18},
        line_kws={"color": "#E69F00"},
    )
    ax.set_xlabel("Tasa del Tesoro a 2 años (%)")
    ax.set_ylabel("Tasa del Tesoro a 10 años (%)")
    st.pyplot(fig)
    plt.close(fig)

with abajo_der:
    diferencial_promedio = filtrado["Diferencial"].mean()
    sentido = "positivo" if diferencial_promedio >= 0 else "negativo"
    st.subheader(
        f"El diferencial promedio fue {sentido} "
        f"({diferencial_promedio:+.2f} puntos porcentuales)"
    )
    filtrado["Diferencial suavizado"] = filtrado["Diferencial"].rolling(
        window=suavizado,
        min_periods=1,
    ).mean()
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(
        filtrado["Fecha"],
        filtrado["Diferencial"],
        color=GRIS,
        linewidth=0.8,
        label="Diferencial diario",
    )
    ax.plot(
        filtrado["Fecha"],
        filtrado["Diferencial suavizado"],
        color=AZUL,
        linewidth=2,
        label=f"Promedio móvil de {suavizado} días",
    )
    ax.axhline(0, color=GRIS, linewidth=1, linestyle="--")
    ax.set_xlabel("Fecha")
    ax.set_ylabel("Diferencial (puntos porcentuales)")
    ax.legend(frameon=False)
    st.pyplot(fig)
    plt.close(fig)

with st.expander("Ver y descargar los datos"):
    st.dataframe(filtrado)
    st.download_button(
        "Descargar CSV",
        filtrado.to_csv(index=False).encode("utf-8"),
        file_name=f"fred_tasas_{inicio}_{fin}.csv",
        mime="text/csv",
    )
