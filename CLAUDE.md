# Proyecto: Newsletter de Insider Trading (Ibex 35 / Mercado Continuo español)

## Idea de negocio

Newsletter en español que analiza semanalmente las operaciones de compra/venta
de directivos y consejeros (insider trading) de empresas cotizadas españolas.
Dato público (vía CNMV) pero sin nadie explicándolo bien en español de forma
accesible y periódica.

**Por qué este ángulo:**
- Datos públicos y legales (CNMV, no hace falta scraping en zona gris)
- Hueco real: no existe una newsletter en español dedicada específicamente a esto
- Es una señal que la gente paga por conocer (decisión de inversión)
- Encaja con el perfil del fundador: analista de datos + programación básica

## Modelo de monetización (por fases)

1. **Fase gratuita**: newsletter semanal gratis para construir audiencia
2. **Fase de pago**: versión premium con histórico, alertas en tiempo real,
   filtros por sector/empresa
3. Posible salida B2B más adelante (venta a gestoras/fondos pequeños)

## Organigrama de agentes (bots)

| Agente | Función | Orden de automatización |
|---|---|---|
| **Recolector** | Extrae operaciones de insiders desde CNMV, guarda en base de datos/CSV | 1º (el más mecánico) |
| **Analista** | Detecta qué operaciones son relevantes (montos grandes, varios insiders a la vez, cambios de tendencia) | 3º (más criterio humano, se automatiza último) |
| **Redactor** | Convierte el análisis en texto claro y ameno en español, con tono propio | 2º |
| **Publicador/Distribuidor** | Programa y envía la newsletter, publica resúmenes en redes | 4º |
| **Atención/Comunidad** | Responde preguntas de suscriptores (fase posterior) | 5º |
| **Gerente** | Coordina a los demás agentes, informa semanalmente de la actividad | 6º (cuando ya haya rutina) |

## Plan de fases

### Fase 0 — Validación manual (2-3 semanas)
Hacer todo el proceso a mano: recolectar datos, analizar, redactar y publicar.
Objetivo: confirmar que el formato interesa antes de automatizar nada, y
definir con precisión los criterios de "qué es relevante".

### Fase 1 — Automatizar el Recolector
Script que se conecta a las fuentes de datos de la CNMV y estructura la
información automáticamente.

### Fase 2 — Automatizar el Redactor
Usando ejemplos reales ya escritos por el fundador como referencia de estilo.

### Fase 3 — Automatizar (parcialmente) el Analista
El agente genera un primer borrador de qué es relevante; el fundador sigue
revisando y ajustando los criterios durante bastante tiempo.

### Fase 4 — Publicador y Gerente
Cuando ya haya rutina y varios agentes funcionando de forma estable.

## Entorno técnico

- **VS Code**: editor de código
- **Claude Code**: agente de desarrollo instalado como extensión en VS Code,
  usado para escribir y mantener el código de cada bot
- **Python**: lenguaje principal para scraping/análisis de datos
- Fuente de datos principal: CNMV (Comisión Nacional del Mercado de Valores)

## Próximos pasos

- [ ] Instalar Claude Code en VS Code (Node.js + extensión + login)
- [ ] Validar acceso a datos de la CNMV (qué formato tienen, si hay API o
      hace falta scraping)
- [ ] Escribir a mano 1-2 ejemplos de la newsletter para definir formato y tono
- [ ] Elegir plataforma de envío (Substack / Beehiiv)
- [ ] Construir el Agente Recolector (primer script)
