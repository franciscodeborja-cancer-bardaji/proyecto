# Integración de IA para informes mensuales

## Alcance

Esta guía describe el contrato de la API de AiKit a partir del OpenAPI `api-1.yaml`
(versión 1.0.0) y la integración implementada en el formulario de informes mensuales.

La aplicación usa IA **exclusivamente para redactar las conclusiones de un informe
mensual**. El resumen ejecutivo, la recopilación, el filtrado, la agrupación y el cálculo
de métricas siguen siendo deterministas y responsabilidad de la aplicación. La IA no se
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

Para el informe mensual el modelo se configura por entorno y no se fija en el código.
Las pruebas controladas del 29 de julio de 2026 mostraron que `aikit/expert`, con límites
de 350, 700 y 4.000 tokens, podía devolver fragmentos no utilizables pese a indicar
`finish_reason: stop`. Con 8.000 tokens de salida dispone de más margen para el
razonamiento interno y la respuesta final, por lo que es el valor operativo. El cliente
rechaza además respuestas cuyo consumo queda a ocho tokens o menos del límite o que no
terminan con puntuación de cierre. Si se envía un alias desconocido, el servidor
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

La implementación usa `stream: false`, una temperatura baja y un límite de salida
definido. El ejemplo siguiente usa datos ficticios y ninguna clave real:

```http
POST /api/inference/chat/completions HTTP/1.1
Host: cms.aikit.es
Authorization: Bearer <AIKIT_API_KEY>
Content-Type: application/json

{
  "model": "aikit/expert",
  "stream": false,
  "temperature": 0.2,
  "max_tokens": 8000,
  "messages": [
    {
      "role": "system",
      "content": "Redacta únicamente las conclusiones de un informe mensual de soporte TI a partir de la lista exhaustiva de hechos permitidos. No añadas causas, resoluciones, actuaciones ni planes. Devuelve solo texto plano."
    },
    {
      "role": "user",
      "content": "DATOS_AGREGADOS_DEL_INFORME={\"period\":{\"year\":2026,\"month\":6},\"alerts\":{\"by_severity\":{\"critical\":0,\"high\":1,\"medium\":1,\"low\":0}},\"allowed_facts\":[\"Hay alertas seleccionadas de rendimiento y almacenamiento.\",\"La cobertura de fotografías diarias es parcial.\"]}"
    }
  ]
}
```

El endpoint no declara un modo de salida estructurado. Las pruebas mostraron que, al
pedir JSON, podía envolverlo en una cerca Markdown; por ello la integración solicita
texto plano y trata `choices[0].message.content` como contenido no confiable. Se valida
su longitud, formato y consistencia mínima antes de guardarlo. No se ejecuta como código
ni se renderiza como HTML sin escape.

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
        "content": "Conclusiones de ejemplo basadas únicamente en los hechos agregados."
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
  petición ni precios por modelo. Tampoco ofrece un parámetro para fijar los tokens de
  entrada: el servicio acepta el contexto y reporta después `prompt_tokens`. La
  integración fija el límite de salida mediante `max_tokens` y minimiza localmente el
  contexto.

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
problemas de red, cuerpo JSON inválido, `choices` vacío, contenido que no cumpla el contrato,
`finish_reason: length` y el fallback de modelo.

Propuesta de resiliencia: timeout configurable, máximo de 2 reintentos solo ante errores
transitorios (`429 rate_limit_exceeded`, `5xx` y red), respeto estricto de `Retry-After`,
backoff exponencial con jitter y ausencia de reintentos para errores permanentes. Si falla
la IA, el informe base debe seguir generándose y las conclusiones quedan pendientes de
redacción manual; nunca se deben inventar textos de sustitución.

## Variables de entorno necesarias

Estas variables forman parte de `app/config.py` y se cargan desde el `.env` local o desde
el gestor de secretos del entorno.

```dotenv
# No usar una clave real en documentación ni control de versiones.
AIKIT_API_KEY=<configurar-en-el-entorno-seguro>
AIKIT_BASE_URL=https://cms.aikit.es
AIKIT_MODEL=aikit/expert
AIKIT_TIMEOUT_SECONDS=90
AIKIT_MAX_TOKENS=8000
AIKIT_TEMPERATURE=0.2
AIKIT_MAX_RETRIES=2
```

| Variable | Obligatoria | Finalidad |
|---|---|---|
| `AIKIT_API_KEY` | Solo para usar IA | Secreto Bearer con scope mínimo `inference`; el resto del informe funciona sin él |
| `AIKIT_BASE_URL` | No, tiene valor por defecto | Permite separar entornos sin dispersar URLs |
| `AIKIT_MODEL` | No, tiene valor por defecto | Alias o familia/nivel elegidos |
| `AIKIT_TIMEOUT_SECONDS` | No, tiene valor por defecto | Timeout total de la petición |
| `AIKIT_MAX_TOKENS` | No, tiene valor por defecto | Límite local de longitud de la salida |
| `AIKIT_TEMPERATURE` | No, tiene valor por defecto | Baja variabilidad en una tarea factual |
| `AIKIT_MAX_RETRIES` | No, tiene valor por defecto | Reintentos transitorios acotados |

No se necesita una variable para endpoints de historial, sitios o administración de claves,
porque no deben consumirse desde la aplicación. El `.env` debe permanecer ignorado por
Git y los logs deben ocultar la cabecera `Authorization`.

## Flujo implementado para el informe mensual

1. El técnico selecciona los elementos del informe y pulsa **Generar conclusiones con IA**.
2. La aplicación guarda primero el borrador y calcula en código los agregados seleccionados.
3. Se excluyen empresa, nombres e identificadores de equipos, usuarios, IP y texto libre.
4. Se construye una lista exhaustiva de hechos permitidos y un prompt versionado que
   prohíbe añadir causas, resoluciones, actuaciones o planes futuros.
5. Se hace una única petición no streaming a
   `POST /api/inference/chat/completions`.
6. Se validan el estado HTTP, el fallback, `finish_reason`, la estructura, la longitud,
   el formato de texto plano, cifras inesperadas, cuantificadores y varias expresiones
   indicativas de interpretaciones no sustentadas.
7. Si la salida es válida, se guarda como **borrador editable**. Nunca se sobrescribe un
   texto existente; para regenerar hay que vaciar el campo.
8. Si la API falla o la salida no supera la validación, el resto del borrador permanece
   guardado y las conclusiones quedan pendientes de redacción manual.
9. El técnico revisa y aprueba el texto antes de cerrar y distribuir el informe.

Durante los pasos 5 y 6, la interfaz muestra un estado accesible de procesamiento,
marca el formulario como ocupado y bloquea sus botones de envío para impedir peticiones
duplicadas. Si la validación falla, el aviso posterior muestra el motivo seguro concreto
y confirma que el borrador se ha conservado.

### Contrato de salida interno

La salida utilizada es texto plano en español, sin título, listas, Markdown, JSON ni
HTML. Debe contener entre 40 y 180 palabras y no superar 2.500 caracteres. Se eligió
texto plano porque las pruebas reales mostraron que el endpoint podía envolver el JSON
solicitado en una cerca Markdown. Las recomendaciones se formulan para revisión humana y
nunca como acciones ya ejecutadas.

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

### Windows 10

Cuando hay equipos Windows 10 seleccionados, el contexto incluye hechos editoriales
obligatorios: el soporte general de Windows 10 Home/Pro y 22H2 terminó el 14 de octubre
de 2025, pero las ediciones LTSC siguen calendarios propios y los equipos inscritos en
ESU pueden continuar recibiendo actualizaciones de seguridad. La conclusión exige
verificar edición y cobertura en vez de declarar que todos los Windows 10 están fuera de
soporte. Fuentes: [ciclo de vida de Windows 10 Home y Pro](https://learn.microsoft.com/en-us/lifecycle/products/windows-10-home-and-pro),
[Windows 10 Enterprise LTSC 2021](https://learn.microsoft.com/en-us/lifecycle/products/windows-10-enterprise-ltsc-2021)
y [programa ESU](https://learn.microsoft.com/en-us/windows/whats-new/extended-security-updates).

## Mantenimiento y pruebas

El cliente, la minimización, el prompt y la validación viven en
`app/services/aikit_conclusions.py`; la acción HTTP se coordina desde
`app/routes/reports.py`. Los límites configurables pertenecen a `app/config.py`
y deben mantenerse sincronizados con `.env.example` y
[CONFIGURACION.md](CONFIGURACION.md).

Ejecuta las pruebas específicas sin una API real:

```powershell
uv run python -m unittest tests.test_aikit_conclusions
```

Estas pruebas cubren anonimización, aceptación/rechazo de respuestas, cercanía
al límite de tokens, hechos de Windows 10, errores de presupuesto, conservación
del borrador y ausencia de sobrescritura. Si cambia el prompt incrementa
`PROMPT_VERSION`, añade casos de regresión y vuelve a revisar manualmente una
muestra representativa antes de activar el cambio. No introduzcas pruebas que
envíen información operativa o consuman presupuesto de producción.
