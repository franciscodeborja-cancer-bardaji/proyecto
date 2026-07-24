# Instrucciones del proyecto

## Fuente autoritativa de Atera

- Para cualquier afirmación sobre la API de Atera, utiliza exclusivamente el portal oficial: `https://api.atera.com/devportal#overview`.
- No uses artículos del centro de soporte, blogs, foros, librerías generadas por terceros ni respuestas de otros modelos como fuente del contrato de la API.
- Si un comportamiento no aparece en el portal oficial, considéralo no verificado. Solicita al usuario el PDF oficial o valida el comportamiento de forma controlada antes de diseñar o desplegar una integración.
- No inventes endpoints, cuerpos, cabeceras, permisos, límites, mecanismos de secretos ni características del plan de Atera.

## Seguridad y auditoría

- No expongas ni guardes tokens en Git, comandos visibles o registros.
- No generes datos falsos en la base operativa para simular evidencias de auditoría.
- Antes de desplegar scripts en Atera, realiza un piloto limitado y verifica la recepción, persistencia, informe y resolución del estado.
