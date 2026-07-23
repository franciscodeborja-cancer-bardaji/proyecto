# Integración de IA para informes mensuales

## Alcance

Esta guía describe una integración futura con la API de AiKit a partir del contrato
OpenAPI `api-1.yaml` (versión 1.0.0). No implica que la integración esté implementada
actualmente.

La aplicación usaría IA **exclusivamente para redactar el resumen ejecutivo y las
conclusiones de un informe mensual**. La recopilación, filtrado, agrupación y cálculo de
métricas seguirían siendo deterministas y responsabilidad de la aplicación. La IA no se
usaría para:

- consultar Atera directamente;
- calcular el `priority_score`, clasificar severidades o decidir el estado de una empresa;
- modificar alertas, equipos, clientes o cualquier otro dato;
- generar el cuerpo completo del informe;
- publicar sitios, consultar el historial de AiKit o administrar claves;
- tomar decisiones operativas sin revisión humana.

La URL base de producción indicada por el contrato es:

```text
https://cms.aikit.es
```

## Autenticación

Las peticiones de inferencia requieren una API key de AiKit en la cabecera HTTP
`Authorization`, usando el esquema Bearer:

```http
Authorization: Bearer <AIKIT_API_KEY>
Content-Type: application/json
```

Las claves se crean en el panel de AiKit, en **Configuración > API Keys**. Según el
contrato, su formato es `aik_` seguido de 64 caracteres hexadecimales. La clave destinada
a esta aplicación debería tener únicamente el scope `inference`, estar activa y, cuando
sea posible, tener caducidad y presupuesto propios.

La clave nunca debe incluirse en el repositorio, en ejemplos, logs, informes ni mensajes
enviados al modelo. Debe almacenarse en `.env` o en el gestor de secretos del entorno. El
token completo solo se muestra al crear o rotar una clave; una rotación invalida el token
anterior inmediatamente.

Los endpoints de gestión de claves no aceptan esta autenticación Bearer: requieren una
sesión de navegador mediante cookie. Por tanto, no formarían parte de la integración de
la aplicación.

## Endpoints disponibles

Todos los paths se resuelven sobre `https://cms.aikit.es`.

| Método y ruta | Finalidad | Autenticación | Uso en Atera Dashboard |
|---|---|---|---|
| `POST /api/inference/chat/completions` | Generar una respuesta de chat, completa o por streaming | Bearer API key | **Sí**, único endpoint necesario |
| `GET /api/history` | Listar chats, imágenes y creaciones; admite paginación, búsqueda, tipo y orden | Bearer API key | No |
| `GET /api/sites` | Listar sitios publicados | Bearer API key | No |
| `POST /api/sites/{token}` | Publicar HTML estático | Bearer API key | No |
| `GET /api/sites/{token}` | Consultar un sitio publicado | Bearer API key | No |
| `DELETE /api/sites/{token}` | Eliminar un sitio publicado | Bearer API key | No |
| `GET /api/api-keys` | Listar claves | Sesión de navegador | No |
| `POST /api/api-keys` | Crear una clave | Sesión de navegador | No |
| `PATCH /api/api-keys/{id}` | Cambiar scopes, estado o presupuesto | Sesión de navegador | No |
| `DELETE /api/api-keys/{id}` | Revocar una clave | Sesión de navegador | No |
| `POST /api/api-keys/{id}/rotate` | Rotar una clave | Sesión de navegador | No |

Detalles relevantes de endpoints no utilizados:

- `GET /api/history`: `limit` entre 1 y 100 (20 por defecto), `offset` desde 0,
  `search`, `type` (`all`, `chat`, `image`, `creation`) y `sort`.
- `POST /api/sites/{token}`: token de 1 a 64 caracteres, HTML de hasta 5 MB y
  expiración de 7 días por defecto o 10 años con `permanent: true`.
- Gestión de claves: máximo de 10 claves personales por usuario y 10 por organización.
  Las claves de organización admiten presupuesto mensual y límite diario.

## Modelos disponibles

El campo `model` es obligatorio y acepta estos formatos:

| Formato | Ejemplos | Significado |
|---|---|---|
| Nivel | `fast`, `expert` | Selección por nivel gestionada por AiKit |
| Familia/nivel | `gpt/fast`, `claude/expert`, `gemini/fast` | Familia y nivel explícitos |
| Alias AiKit | `aikit/fast`, `aikit/expert` | Equivalente al nivel gestionado |

Familias declaradas: `gpt`, `claude`, `gemini`, `deepseek` y `grok`. Niveles:
`fast` (más rápido y económico) y `expert` (más capaz).

Para el informe mensual se recomienda configurar el modelo, no fijarlo en el código. Un
punto de partida razonable es `aikit/expert` para priorizar fidelidad de redacción. Si el
coste o la latencia son más importantes, se puede evaluar `aikit/fast` con un conjunto de
informes de prueba y criterios de aceptación. Si se envía un alias desconocido, el servidor
puede degradar silenciosamente a `aikit/fast` y devolver la cabecera
`X-AiKit-Model-Fallback: aikit/fast`; el cliente debe detectarla, registrarla sin datos
sensibles y marcar el borrador para revisión.

## Formato de la petición de inferencia

`POST /api/inference/chat/completions` recibe `application/json`. Son obligatorios
`model` y `messages`; `messages` debe contener al menos un elemento.

| Campo | Tipo | Reglas |
|---|---|---|
| `model` | string | Obligatorio; uno de los formatos descritos arriba |
| `messages` | array | Obligatorio, mínimo un mensaje |
| `messages[].role` | string | `system`, `user`, `assistant` o `tool` |
| `messages[].content` | string o null | Contenido del mensaje |
| `messages[].name` | string | Opcional |
| `messages[].tool_call_id` | string | Solo para mensajes con rol `tool` |
| `stream` | boolean | Opcional, `false` por defecto |
| `temperature` | number | Opcional, entre 0 y 2 |
| `max_tokens` | integer | Opcional, mínimo 1 |
| `top_p` | number | Opcional, entre 0 y 1 |
| `stop` | string o array de strings | Secuencias que detienen la generación |

Para este caso se recomienda `stream: false`, una temperatura baja (por ejemplo, `0.2`) y
un límite de salida definido. El ejemplo siguiente usa datos ficticios y ninguna clave
real:

```http
POST /api/inference/chat/completions HTTP/1.1
Host: cms.aikit.es
Authorization: Bearer <AIKIT_API_KEY>
Content-Type: application/json

{
  "model": "aikit/expert",
  "stream": false,
  "temperature": 0.2,
  "max_tokens": 700,
  "messages": [
    {
      "role": "system",
      "content": "Redacta únicamente el resumen y las conclusiones de un informe mensual de soporte TI. Usa solo los datos suministrados, no infieras causas ni inventes cifras. Devuelve JSON válido con las claves resumen y conclusiones."
    },
    {
      "role": "user",
      "content": "Periodo: 2026-06. Datos agregados: empresas=9; alertas_abiertas=14; críticas=1; altas=3; medias=7; bajas=3; equipos_afectados=8; parches_pendientes=26; reinicios_pendientes=4. Variación frente al mes anterior: alertas_abiertas=-12%; críticas=sin_cambio. Incidencias destacadas validadas: [ejemplo anonimizado]."
    }
  ]
}
```

Aunque el endpoint no declara un modo de salida JSON estructurado, el prompt puede pedir
JSON. La aplicación debe tratar `choices[0].message.content` como texto no confiable:
extraerlo, intentar validarlo contra un esquema propio con dos strings (`resumen` y
`conclusiones`) y rechazar cualquier contenido adicional o malformado. No se debe ejecutar
como código ni renderizar como HTML sin escape.

## Formato de las respuestas

### Respuesta completa

Con `stream: false`, una respuesta `200` tiene formato compatible con OpenAI:

```json
{
  "id": "chatcmpl-ejemplo",
  "object": "chat.completion",
  "created": 1784764800,
  "model": "aikit/expert",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "{\"resumen\":\"Texto de ejemplo.\",\"conclusiones\":\"Texto de ejemplo.\"}"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 240,
    "completion_tokens": 110,
    "total_tokens": 350
  }
}
```

`finish_reason` puede ser `stop` o `length`. Si es `length`, la salida puede estar
truncada y no debe incorporarse al informe. Deben conservarse para observabilidad el
modelo efectivo y los contadores de `usage`, pero no el prompt completo si contiene datos
operativos.

### Streaming

Con `stream: true`, el servidor responde como `text/event-stream`. Cada evento contiene
una línea `data:` con un objeto `chat.completion.chunk`; el texto llega en
`choices[].delta.content` y el flujo termina con `data: [DONE]`. No se recomienda para la
generación en segundo plano del informe mensual, porque la respuesta completa simplifica
la validación y los reintentos.

## Límites y costes

- Límite general: **100 peticiones por minuto por API key**, en una ventana deslizante de
  60 segundos.
- Al superarlo, la API devuelve `429` y la cabecera `Retry-After` con los segundos que hay
  que esperar.
- El coste de inferencia se imputa al propietario de la clave y cuenta contra los límites
  de su organización.
- Una clave de organización puede tener `monthlyCapCents` y `reqPerDay`. Si se crea sin
  presupuesto explícito, el contrato indica un valor seguro por defecto de 5.000 céntimos
  (50 EUR) al mes.
- El contrato no especifica límites máximos de contexto, de `max_tokens`, de tamaño de la
  petición ni precios por modelo. No deben asumirse valores: habrá que confirmarlos en el
  servicio antes de producción y limitar localmente el tamaño del contexto.

El proceso mensual debería realizar una sola petición por informe cuando sea posible. Los
reintentos cuentan como peticiones y pueden tener coste.

## Errores y estrategia de manejo

Los errores del endpoint de inferencia usan esta envoltura:

```json
{
  "error": {
    "message": "Descripción del error",
    "type": "rate_limit_error",
    "code": "rate_limit_exceeded",
    "param": null
  }
}
```

| Estado | Significado | Tratamiento recomendado |
|---|---|---|
| `400` | Cuerpo malformado o campos obligatorios ausentes | No reintentar sin corregir la petición; registrar metadatos seguros |
| `401` | Clave ausente, inválida, expirada o sin autenticación válida | No reintentar; revisar secreto, estado y scope `inference` |
| `429` / `rate_limit_exceeded` | Más de 100 peticiones por minuto | Esperar `Retry-After` y reintentar con backoff y jitter |
| `429` / `MONTHLY_CAP_EXCEEDED` | Presupuesto mensual de la clave agotado | No reintentar hasta ampliar el presupuesto o el reinicio mensual |
| `429` / `DAILY_LIMIT_EXCEEDED` | Límite diario de la clave alcanzado | No reintentar hasta el siguiente periodo diario |
| `500` | Error interno del servidor | Reintentar de forma acotada con backoff; si persiste, generar el informe sin textos de IA |

Los tipos de error declarados son `invalid_request_error`, `authentication_error`,
`not_found`, `rate_limit_error` y `server_error`. También deben manejarse timeouts,
problemas de red, JSON inválido, `choices` vacío, contenido que no cumpla el esquema,
`finish_reason: length` y el fallback de modelo.

Propuesta de resiliencia: timeout configurable, máximo de 2 reintentos solo ante errores
transitorios (`429 rate_limit_exceeded`, `5xx` y red), respeto estricto de `Retry-After`,
backoff exponencial con jitter y ausencia de reintentos para errores permanentes. Si falla
la IA, el informe base debe seguir generándose con resumen y conclusiones marcados como
pendientes de redacción manual; nunca se deben inventar textos de sustitución.

## Variables de entorno necesarias

Estas variables serían necesarias al implementar la integración. **Todavía no forman
parte de `app/config.py` ni de `.env.example`; esta sección define la configuración
propuesta, no el estado actual del código.**

```dotenv
# No usar una clave real en documentación ni control de versiones.
AIKIT_API_KEY=<configurar-en-el-entorno-seguro>
AIKIT_BASE_URL=https://cms.aikit.es
AIKIT_MODEL=aikit/expert
AIKIT_TIMEOUT_SECONDS=30
AIKIT_MAX_TOKENS=700
AIKIT_TEMPERATURE=0.2
AIKIT_MAX_RETRIES=2
```

| Variable | Obligatoria | Finalidad |
|---|---|---|
| `AIKIT_API_KEY` | Sí | Secreto Bearer con scope mínimo `inference` |
| `AIKIT_BASE_URL` | Sí, con valor por defecto | Permite separar entornos sin dispersar URLs |
| `AIKIT_MODEL` | Sí, con valor por defecto | Alias o familia/nivel elegidos |
| `AIKIT_TIMEOUT_SECONDS` | Sí, con valor por defecto | Timeout total de la petición |
| `AIKIT_MAX_TOKENS` | Sí, con valor por defecto | Límite local de longitud de la salida |
| `AIKIT_TEMPERATURE` | Sí, con valor por defecto | Baja variabilidad en una tarea factual |
| `AIKIT_MAX_RETRIES` | Sí, con valor por defecto | Reintentos transitorios acotados |

No se necesita una variable para endpoints de historial, sitios o administración de claves,
porque no deben consumirse desde la aplicación. El `.env` debe permanecer ignorado por
Git y los logs deben ocultar la cabecera `Authorization`.

## Flujo propuesto para el informe mensual

1. Sincronizar y validar los datos de Atera antes de cerrar el periodo. Si están obsoletos
   o la última sincronización falló, no solicitar la redacción.
2. Calcular en código todas las métricas del periodo y su comparación con el mes anterior:
   empresas, alertas por severidad, equipos afectados, parches, reinicios, tendencias y
   hechos destacados previamente validados.
3. Aplicar minimización de datos. Enviar cifras agregadas y etiquetas anonimizadas; excluir
   API keys, usuarios, IP, nombres de equipos, texto libre sensible y cualquier dato que no
   sea necesario para redactar.
4. Construir un prompt versionado que ordene usar solo los hechos suministrados, distinguir
   dato de interpretación, no atribuir causas no demostradas y devolver únicamente
   `resumen` y `conclusiones`.
5. Hacer una única petición no streaming a `POST /api/inference/chat/completions`.
6. Validar estado HTTP, ausencia de fallback inesperado, `finish_reason`, estructura de la
   respuesta y JSON interno. Comprobar además que las cifras mencionadas estén presentes en
   los datos de entrada.
7. Insertar los dos textos como **borrador** en sus secciones del informe. El resto del
   documento se genera con plantillas y datos deterministas.
8. Exigir revisión y aprobación humana antes de distribuir el informe. Conservar solo la
   trazabilidad mínima: periodo, versión del prompt, modelo efectivo, `id`, uso de tokens,
   resultado de validación y aprobación; no guardar la clave ni el prompt con datos
   sensibles.

### Contrato de salida interno recomendado

```json
{
  "resumen": "Síntesis factual del estado del mes y de sus cambios relevantes.",
  "conclusiones": "Conclusiones prudentes y acciones sugeridas basadas solo en los datos."
}
```

Ambos valores deben ser strings no vacíos y tener límites locales de longitud. No se
admiten campos adicionales. Las recomendaciones deben formularse para revisión humana y
no como acciones ya ejecutadas.

## Controles de seguridad y calidad

- Principio de mínimo privilegio: clave separada con scope `inference` y presupuesto
  limitado.
- Privacidad por diseño: enviar solo agregados anonimizados y documentar qué campos salen
  del sistema.
- Protección frente a prompt injection: tratar títulos y observaciones procedentes de
  Atera como datos delimitados, nunca como instrucciones; preferir agregaciones y
  categorías controladas.
- Validación factual: contrastar automáticamente números, periodo y tendencias citados con
  el payload de origen.
- Revisión humana obligatoria: la salida es un borrador editorial, no una fuente de verdad.
- Degradación segura: si AiKit no está disponible, el informe se completa sin IA y queda
  pendiente la redacción manual.
- Observabilidad sin secretos: registrar latencia, estado, modelo, fallback y tokens, pero
  no cabeceras, claves ni contenido operativo sensible.
- Pruebas previas: evaluar casos normales, datos vacíos, cambios bruscos, truncamiento,
  respuestas malformadas y afirmaciones no sustentadas antes de activar el uso real.

