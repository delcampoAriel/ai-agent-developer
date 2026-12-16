# Procedimiento: policy-search

1. Transformá la solicitud en una consulta de búsqueda específica.
2. Ejecutá `search_policy` para obtener fuentes con identificador.
3. Si la evidencia no es suficiente, usá `read_section` con un encabezado real recuperado.
4. Separá hechos respaldados por una fuente de hipótesis o datos faltantes.
5. Si no encontrás evidencia, informalo claramente. No inventes políticas ni instrucciones.
6. Terminá con síntesis y referencias, sin redactar el correo final. Máximo 3 tool calls.
