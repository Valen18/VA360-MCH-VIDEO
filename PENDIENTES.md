# Pendientes — Video Pipeline

## Estado actual
- [x] Ollama + gemma3:12b funcionando
- [x] Gemini API (imágenes) funcionando
- [x] Edge TTS Brian SSML dark (voz probada, falta elegir variante final: v1/v2/v3)
- [x] Whisper CUDA (RTX 5070) funcionando
- [x] Wan 2.2 I2V modelo descargado (14GB), primer clip generándose ahora
- [x] MoviePy + ImageMagick configurado
- [x] Pillow/MoviePy 1.x compatibilidad parcheada
- [x] Guión técnico escrito (`guion-tecnico.md`)

## Pipeline nuevo (según guion-tecnico.md)

### 1. `generate_script.py` — Guión JSON estructurado
- [ ] El LLM genera el JSON con escenas, tipos (animated/static_kenburns), timings, prompts
- [ ] Criterios automáticos para decidir qué animar (hook, acción, cierre → animated; resto → kenburns)
- [ ] Regla del 30-40% máximo animado

### 2. `generate_images.py` — Batch de imágenes
- [ ] Lee el JSON del guión
- [ ] Genera TODAS las imágenes en batch (Gemini API)
- [ ] Resolución 1080x1920 (9:16)
- [ ] Guarda en `output/{id}/assets/`

### 3. `generate_video.py` — Animación IA (solo escenas `animated`)
- [ ] Usa Wan 2.2 via WanGP API para animar solo las escenas marcadas
- [ ] Input: imagen + motion_description del JSON
- [ ] Output: clip 3-5s por escena animada
- [ ] Máximo 2-3 clips por short

### 4. `generate_kenburns.py` — Ken Burns (escenas `static_kenburns`)
- [ ] Implementar con MoviePy (resize + crop progresivo)
- [ ] Direcciones: zoom_in, zoom_out, pan_left, pan_right, pan_up, pan_down
- [ ] Intensidad configurable desde el JSON
- [ ] Coste cero, instantáneo

### 5. `generate_audio.py` — TTS + Música
- [ ] Edge TTS Brian con SSML dark (pausas, tono descendente)
- [ ] Pool de música por estilo (ambient, cinematic, etc.)
- [ ] Mezcla: narración al frente, música al volumen del JSON
- [ ] Conseguir música real royalty-free (actualmente solo tenemos un tono generado)

### 6. `generate_subtitles.py` — Subtítulos word-by-word
- [ ] WhisperX para forced alignment (timestamps por palabra)
- [ ] Formato ASS con highlight palabra a palabra (estilo CapCut/Hormozi)
- [ ] Fuente bold, sombra/outline, parte baja de pantalla
- [ ] Instalar whisperx (`pip install whisperx`)

### 7. `compose.py` — Composición final
- [ ] Lee el JSON del guión
- [ ] Concatena clips animados + Ken Burns en orden
- [ ] Añade audio (narración + música mezclada)
- [ ] Añade subtítulos ASS
- [ ] Aplica overlay (grain/partículas)
- [ ] Export: MP4 H.264, 1080x1920, 30fps, 8-12 Mbps

### 8. Overlays
- [ ] Conseguir/crear overlays en loop: grain, partículas, light leak (.webm o .mov)
- [ ] Blend mode multiply/screen con opacidad configurable

### 9. Publicación
- [ ] Integración con YouTube API (o Selenium como ya tiene MoneyPrinterV2)
- [ ] Programación nocturna 22:00-07:00 Madrid
- [ ] Cola de publicación para el día siguiente

## Assets pendientes
- [ ] Música royalty-free real (pool por categoría: ambient_chill, epic_cinematic, dark_ambient)
- [ ] Overlays en loop (.webm): grain, partículas, light leak
- [ ] Fuente Montserrat-Bold.ttf o similar para subtítulos
- [ ] Logo para watermark/intro

## Decisiones pendientes
- [ ] Elegir variante de voz Brian dark (v1/v2/v3 — muestras en `.mp/`)
- [ ] ffmpeg vs MoviePy para composición final (MoviePy es más fácil de integrar, ffmpeg más rápido)
- [ ] Confirmar que Wan 2.2 funciona estable con 12GB VRAM (primer test en curso)

## Estructura de carpetas objetivo
```
D:\Test\moneyprinter\
├── guion-tecnico.md
├── PENDIENTES.md          ← este archivo
├── MoneyPrinterV2/        ← repo original (referencia)
├── Wan2GP/                ← motor de animación IA
└── pipeline/              ← NUEVO pipeline modular
    ├── config.json
    ├── src/
    │   ├── generate_script.py
    │   ├── generate_images.py
    │   ├── generate_video.py
    │   ├── generate_kenburns.py
    │   ├── generate_audio.py
    │   ├── generate_subtitles.py
    │   ├── compose.py
    │   └── publish.py
    ├── overlays/
    ├── music/
    ├── fonts/
    └── output/
```
