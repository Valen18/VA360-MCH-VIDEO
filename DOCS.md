# MoneyMachine — Documentación Completa

## Qué es

MoneyMachine es un sistema automatizado de generación y publicación de YouTube Shorts. Genera videos completos (guión, imágenes, narración, subtítulos, composición) y los publica automáticamente en YouTube, todo con coste cero usando IA local y APIs gratuitas.

---

## Arquitectura

```
MoneyMachine
├── Webapp (Flask)          → Gestión visual de canales, videos, pipeline
├── Scheduler (daemon)      → Automatización: genera de noche, publica de día
├── Pipeline (scripts)      → 6 pasos de generación de video
├── Publisher (Selenium)     → Sube a YouTube con Firefox headless
└── Stats Scraper           → Recoge métricas de YouTube Studio
```

### Stack tecnológico

| Componente | Tecnología | Coste |
|-----------|-----------|-------|
| LLM (guiones) | Ollama + gemma3:12b | Gratis (local) |
| Imágenes | Gemini API | Gratis (free tier ~1500 req/día) |
| Animación | Wan 2.2 I2V / Ken Burns | Gratis (local, GPU) |
| Voz | Edge TTS (Microsoft) | Gratis |
| Subtítulos | Faster-Whisper (CUDA) | Gratis (local) |
| Composición | MoviePy | Gratis |
| Publicación | Selenium + Firefox | Gratis |
| Webapp | Flask + SQLite | Gratis |

---

## Estructura de archivos

```
moneyprinter/
├── DOCS.md                          ← Este archivo
├── PENDIENTES.md                    ← TODOs
├── guion-tecnico.md                 ← Especificación técnica del pipeline
├── logo.png                         ← Channel logo
├── start_moneymachine.bat           ← Arranca webapp + scheduler
├── stop_moneymachine.bat            ← Para todo
├── install_task.bat                 ← Registra en Task Scheduler (ejecutar como admin)
│
├── webapp/                          ← Aplicación web Flask
│   ├── app.py                       ← Servidor web principal
│   ├── bridge.py                    ← Puente DB → Pipeline (convierte config canal → pipeline)
│   ├── publisher.py                 ← Upload a YouTube con Selenium
│   ├── scheduler.py                 ← Daemon de automatización
│   ├── scheduler_status.py          ← Estado compartido scheduler ↔ webapp
│   ├── pipeline.db                  ← Base de datos SQLite
│   ├── templates/                   ← HTML templates (Tailwind CSS)
│   │   ├── base.html
│   │   ├── dashboard.html
│   │   ├── channel_detail.html
│   │   ├── channel_form.html
│   │   ├── pipeline_editor.html
│   │   └── video_detail.html
│   └── static/uploads/             ← Assets subidos por canal
│
├── pipeline/                        ← Motor de generación de video
│   ├── config.json                  ← Config generada automáticamente desde la DB
│   ├── src/
│   │   ├── run_pipeline.py          ← Orquestador (ejecuta los 6 pasos)
│   │   ├── generate_script.py       ← [1] LLM genera JSON estructurado
│   │   ├── generate_images.py       ← [2] Gemini genera imágenes
│   │   ├── generate_video.py        ← [3a] Wan 2.2 animación IA
│   │   ├── generate_kenburns.py     ← [3b] Ken Burns con MoviePy
│   │   ├── generate_audio.py        ← [4] Edge TTS + música
│   │   ├── generate_subtitles.py    ← [5] Whisper word-level
│   │   └── compose.py              ← [6] Composición final MoviePy
│   ├── overlays/                    ← Partículas, grain, etc.
│   ├── music/                       ← Música de fondo
│   ├── fonts/                       ← Fuentes para subtítulos
│   ├── assets/                      ← Logo, etc.
│   └── output/                      ← Videos generados (por proyecto)
│
├── MoneyPrinterV2/                  ← Repo original (referencia + venv)
│   └── venv/                        ← Virtual environment Python 3.12
│
└── Wan2GP/                          ← Motor de animación IA (Wan 2.2)
    ├── venv/                        ← Su propio venv
    └── ckpts/                       ← Modelos descargados (~14GB)
```

---

## Cómo arrancar

### Inicio rápido
```
Doble click en: moneyprinter/start_moneymachine.bat
```
Esto arranca la webapp (puerto 5000) y el scheduler en ventanas minimizadas.

### Parar todo
```
Doble click en: moneyprinter/stop_moneymachine.bat
```

### Inicio automático con Windows
```
Click derecho en install_task.bat → Ejecutar como administrador
```
Se registra en el Task Scheduler de Windows. Se arranca al iniciar sesión.

### Manual (2 terminales)
```bash
# Terminal 1: Webapp
cd moneyprinter/webapp
moneyprinter/MoneyPrinterV2\venv\Scripts\python.exe app.py

# Terminal 2: Scheduler
cd moneyprinter/webapp
moneyprinter/MoneyPrinterV2\venv\Scripts\python.exe scheduler.py
```

### Flags del scheduler
```bash
python scheduler.py              # Normal (respeta horarios)
python scheduler.py --now         # Fuerza generación inmediata
python scheduler.py --publish     # Fuerza publicación inmediata
```

---

## Webapp — MoneyMachine

**URL:** http://localhost:5000

### Dashboard
- Estado del scheduler (running/stopped, modo actual)
- Contadores globales (total videos, publicados, ready, generando)
- Activity Log en tiempo real (auto-refresh cada 10s)
- Lista de canales
- Videos recientes

### Canal → Detalle
- Stats rápidas del canal
- Añadir ideas manualmente
- "AI Generate 5 Ideas" — genera ideas con Ollama (aprende de videos exitosos)
- Tabla de videos con status y acciones
- Botón AUTO ON/OFF — activa/desactiva generación automática

### Canal → Settings (Edit)
Toda la configuración del canal:
- Basic: nombre, nicho, idioma, tagline
- Branding: colores, YouTube channel name, Firefox profile, visibilidad
- LLM: modelo Ollama, URL
- Imágenes: proveedor, modelo, aspect ratio
- Voz: voice, rate, pitch, SSML on/off
- Subtítulos: color, stroke, tamaño, posición
- Música: estilo, volumen
- Overlay: on/off, opacidad, blend mode
- Animación: on/off, % máximo, steps
- Video: FPS, duración, bitrate
- Schedule: horario, timezone

### Canal → Pipeline Editor
Vista visual del pipeline con los 6 pasos editables. Upload de assets (overlays, música, fuentes).

### Video → Detalle
- Status con badge de color
- URL de YouTube (clickeable cuando publicado)
- Preview del video
- Barra de progreso paso a paso cuando está generando (auto-refresh 3s)
- Script breakdown (escenas con tipo animated/kenburns)
- Stats de rendimiento (views, likes, comments, chart)

---

## Pipeline de generación — Los 6 pasos

### 1. Script (`generate_script.py`)
- Ollama genera un JSON estructurado con escenas
- Cada escena tiene: tipo (animated/static_kenburns), prompt de imagen, timing, transiciones
- Regla del 40%: máximo 40% de escenas animadas con IA

### 2. Images (`generate_images.py`)
- Gemini API genera una imagen 9:16 por escena
- Todas las imágenes se generan en batch
- ~3-5 segundos por imagen

### 3a. Animation (`generate_video.py`)
- Solo escenas marcadas como "animated"
- Usa Wan 2.2 I2V via WanGP API
- ~10-15 min por clip (480p, 5s, 20 steps)
- Fallback a Ken Burns si falla

### 3b. Ken Burns (`generate_kenburns.py`)
- Todas las escenas "static_kenburns"
- MoviePy: resize + crop progresivo
- Direcciones: zoom_in, zoom_out, pan_left, pan_right, pan_up
- Instantáneo, sin GPU

### 4. Audio (`generate_audio.py`)
- Edge TTS con SSML progresivo (cada frase más lenta y grave)
- Voz: en-US-BrianNeural por defecto
- Música de fondo mezclada al volumen configurado
- Pausas dramáticas entre frases (700ms-1200ms progresivo)

### 5. Subtitles (`generate_subtitles.py`)
- Faster-Whisper con CUDA (word-level timestamps)
- Genera SRT + JSON de palabras
- Agrupadas en chunks de 3 palabras

### 6. Compose (`compose.py`)
- Concatena clips (animados + Ken Burns) con transiciones
- Añade audio mezclado (voz + música)
- Añade subtítulos (amarillos, bold, parte baja)
- Añade overlay de partículas (screen blend)
- Añade logo watermark (esquina superior derecha)
- Export: MP4 H.264, 1080x1920, 30fps

---

## Scheduler — Automatización

### Horarios (Europe/Madrid)

| Día | Generación | Publicación |
|-----|-----------|-------------|
| Lunes-Viernes | 22:00 - 07:00 | 10:00 - 22:00 |
| Sábado-Domingo | 19:00 - 08:00 | 10:00 - 19:00 |

### Ciclo de generación (cada 5 min)
1. Verifica canales con AUTO ON
2. Rellena buffer de ideas si faltan (IA genera basándose en top performers)
3. Coge la siguiente idea en cola
4. Lanza pipeline en thread separado
5. Un video a la vez por canal

### Ciclo de publicación (cada 30 min)
1. Solo a partir de las 10:00
2. Publica 1 video por ciclo por canal
3. 1 video cada 30 minutos = máximo ~20/día
4. Firefox headless, cambio de canal automático
5. Si falla, reintenta en el siguiente ciclo

### Ciclo de stats (a las 12:00 y 18:00)
1. Abre YouTube Studio por cada video publicado
2. Scrapea views, likes, comments
3. Guarda en DB (1 entrada por día por video)

### Generación inteligente de ideas
- Sin datos: modo exploración (ideas diversas)
- Con datos: 60% inspiradas en top performers, 40% experimentales
- Deduplica contra topics existentes
- Buffer configurable (default 25 ideas por canal)

---

## Publicación — Multi-canal

Todos los canales comparten la misma cuenta de Google / perfil de Firefox.

### Configuración por canal
1. **YouTube Channel Name**: nombre exacto del canal en YouTube
2. **Firefox Profile**: ruta al perfil de Firefox (misma para todos los canales)
3. **Publish Visibility**: public / unlisted / private

### Flujo de cambio de canal
1. Abre YouTube Studio
2. Busca el canal por nombre en el account switcher
3. Cambia al canal correcto
4. Sube el video

### Crear un nuevo canal
1. Crear el canal en YouTube (misma cuenta de Google)
2. En MoneyMachine webapp → New Channel
3. Configurar: nombre, nicho, idioma, YouTube Channel Name
4. Ajustar pipeline (voz, subtítulos, overlay, etc.)
5. Activar AUTO ON
6. El scheduler se encarga del resto

---

## Requisitos del sistema

| Componente | Requisito |
|-----------|-----------|
| OS | Windows 11 |
| Python | 3.12+ |
| GPU | NVIDIA con CUDA (RTX 5070 12GB o similar) |
| RAM | 32GB recomendado |
| Ollama | Instalado con modelo (gemma3:12b) |
| Firefox | Instalado, con perfil logueado en YouTube |
| ImageMagick | Instalado (para subtítulos MoviePy) |
| Espacio disco | ~50GB (modelos + videos generados) |

---

## Dependencias Python (venv en MoneyPrinterV2/)

Principales:
- flask, flask-sqlalchemy
- edge-tts
- ollama
- moviepy==1.0.3
- Pillow
- faster-whisper
- selenium, webdriver_manager
- soundfile, numpy
- requests (Gemini API)
- tzdata

---

## Solución de problemas

### El scheduler no arranca
```bash
# Verificar que Ollama está corriendo
ollama list

# Verificar Python
moneyprinter/MoneyPrinterV2\venv\Scripts\python.exe --version
```

### Video en "generating" atascado
```bash
cd moneyprinter/webapp
moneyprinter/MoneyPrinterV2\venv\Scripts\python.exe -c "
from app import app, db, Video
with app.app_context():
    for v in Video.query.filter_by(status='generating').all():
        v.status = 'idea'
    db.session.commit()
    print('Reset done')
"
```

### Firefox no se abre para publicar
- Cerrar TODAS las ventanas de Firefox antes de publicar
- Verificar ruta del perfil en Settings del canal
- El perfil debe estar logueado en YouTube

### Audio lee etiquetas XML
- Verificar que `use_ssml=True` en config del canal
- El fix está en `generate_audio.py`: genera cada frase por separado y concatena

### Imágenes de Gemini fallan
- Verificar variable de entorno: `echo %GEMINI_API_KEY%`
- Free tier: ~1500 requests/día

### Wan 2.2 genera clip negro
- Usar `image_start` como parámetro (no `image_path`)
- Requiere mucha RAM (~28GB), cerrar otros programas
- Si falla, el pipeline usa Ken Burns como fallback

### Limpiar videos generados
```bash
# Borrar outputs antiguos
del /S /Q moneyprinter/pipeline\output\*
```

---

## Costes

| Recurso | Coste mensual |
|---------|--------------|
| Gemini API (imágenes) | $0 (free tier) |
| Edge TTS (voz) | $0 (gratis) |
| Ollama (LLM) | $0 (local) |
| Whisper (subtítulos) | $0 (local) |
| Wan 2.2 (animación) | $0 (local) |
| YouTube upload | $0 |
| Electricidad GPU | ~$5-10 |
| **TOTAL** | **~$5-10/mes** |

---

## Roadmap

- [ ] YouTube Data API v3 para stats más precisas (en vez de scraping)
- [ ] Wan 2.2 animación integrada (resolver problema de RAM/VRAM)
- [ ] Word-by-word highlight en subtítulos (estilo CapCut)
- [ ] Thumbnails automáticos con texto overlay
- [ ] Multi-plataforma: TikTok, Instagram Reels
- [ ] A/B testing de títulos
- [ ] Dashboard con gráficas de rendimiento
- [ ] Música royalty-free real (descargar packs)
