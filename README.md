# optimizacion-portafolios

Servicio REST desarrollado con FastAPI para estimar la distribución óptima de un portafolio a partir de retornos diarios.

## Método de optimización

El servicio utiliza **optimización de media-varianza de Markowitz** con el siguiente objetivo:

- Maximizar el retorno esperado anualizado del portafolio.
- Respetar un nivel máximo de riesgo definido por el cliente.
- Respetar el peso máximo permitido para cada activo.
- Exigir que la suma de los pesos sea igual a 1.
- Impedir posiciones cortas: cada peso debe estar entre 0 y `max_weight`.

La métrica de riesgo utilizada es la **volatilidad anualizada**:

$$
\sigma_p = \sqrt{w^T \Sigma w}
$$

En esta expresión, $w$ representa los pesos del portafolio y $\Sigma$ la matriz de covarianza anualizada obtenida a partir de los retornos diarios.

En consecuencia, el problema resuelto es:

$$
\begin{aligned}
\max_w \quad & \mu^T w \\
\text{sujeto a} \quad & \sum_i w_i = 1 \\
& 0 \leq w_i \leq \text{max\_weight} \\
& \sqrt{w^T \Sigma w} \leq \text{risk\_level}
\end{aligned}
$$

### ¿Por qué se eligió este método?

Markowitz fue seleccionado como primera versión porque:

- Es un modelo clásico, explicable y ampliamente utilizado para asignación de activos.
- Permite expresar directamente las restricciones solicitadas: riesgo máximo y peso máximo por activo.
- Es apropiado para una API sencilla y con tiempos de respuesta cortos.
- El riesgo puede calcularse de forma cuantitativa y reproducible a partir de la matriz de covarianza.

## Métricas de riesgo consideradas

- **Volatilidad:** desvío estándar del retorno del portafolio. Es la métrica implementada por su simplicidad y compatibilidad directa con Markowitz.
- **VaR:** estima la pérdida máxima esperada bajo una confianza determinada.
- **CVaR:** estima la pérdida promedio durante los peores escenarios y captura mejor las colas de distribución.
- **Beta:** mide el riesgo relativo respecto de un índice o benchmark.
- **Maximum Drawdown:** mide la mayor caída acumulada entre un máximo histórico y el mínimo posterior.

## Criterios de optimalidad considerados

- **Maximizar retorno sujeto a riesgo máximo:** criterio implementado, alineado con el parámetro `risk_level`.
- **Maximizar Sharpe ratio:** maximiza el retorno ajustado por riesgo.
- **Minimizar riesgo sujeto a retorno objetivo:** fija un rendimiento mínimo y minimiza la volatilidad.
- **Risk parity:** distribuye el riesgo de manera equilibrada entre activos.

## Modelos alternativos

Durante el diseño también se evaluaron otros modelos:

- **Black-Litterman:** incorpora vistas o estimaciones del inversionista, pero requiere supuestos adicionales.
- **Optimización CVaR:** reduce exposición a pérdidas extremas, pero tiene mayor complejidad computacional.
- **Optimización robusta:** considera incertidumbre en retornos y covarianzas, pero requiere modelar conjuntos de incertidumbre.

## Endpoint

### `POST /optimize-portfolio`

Recibe un archivo CSV de retornos diarios, el nivel máximo de riesgo y el peso máximo por activo mediante `multipart/form-data`.

Parámetros:

- `file`: archivo CSV. Las columnas representan tickers y las filas representan observaciones de retornos diarios.
- `risk_level`: nivel máximo de volatilidad anualizada permitida.
- `max_weight`: peso máximo permitido por activo, como número decimal entre 0 y 1.

Ejemplo:

```bash
curl -X POST http://<YOUR_SERVICE_URL>/optimize-portfolio \
  -F "file=@returns.csv" \
  -F "risk_level=1.0" \
  -F "max_weight=0.15"
```

Respuesta esperada:

```json
{
  "optimal_portfolio": {
    "ticker_1": 0.15,
    "ticker_2": 0.1
  }
}
```

## Instalación y ejecución

Este proyecto utiliza `uv` para administrar Python y las dependencias.

```bash
uv sync
uv run fastapi dev main.py
```

La API estará disponible en `http://127.0.0.1:8000`. La documentación interactiva se encuentra en `http://127.0.0.1:8000/docs`.

## Pruebas

```bash
uv run pytest -q
```

Las pruebas cubren el estado básico del servicio, la optimización con el CSV de ejemplo y la validación de archivos con extensión incorrecta.

## Ejemplo contra el servicio local

```bash
curl -X POST http://127.0.0.1:8000/optimize-portfolio \
  -F "file=@docs/returns.csv" \
  -F "risk_level=1.0" \
  -F "max_weight=0.15"
```
