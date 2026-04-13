# Guión Técnico — Pipeline de Shorts Automáticos con IA Local

## Objetivo
Generar vídeos cortos (shorts/reels) de forma automática combinando:
- Imágenes generadas por IA (local)
- Animación selectiva (solo las imágenes que lo merezcan)
- Efectos Ken Burns para imágenes estáticas
- Subtítulos sincronizados
- Música de fondo
- Overlay animado (máscara/shape con transparencia)

## Arquitectura del Pipeline

```
[1. Input] → [2. Guión IA] → [3. Assets] → [4. Composición] → [5. Export] → [6. Publicación]
```

---

## 1. INPUT
- **Tema/prompt** del short (texto o JSON)
- **Duración objetivo:** 50-60 segundos
- **Formato:** 9:16 (1080x1920)
- **FPS:** 30

## 2. GENERACIÓN DEL GUIÓN (LLM local o API)
El LLM recibe el tema y genera un JSON estructurado:

```json
{
  "title": "Título del short",
  "duration_seconds": 45,
  "audio": {
    "narration_text": "Texto completo de la narración",
    "music_style": "ambient_chill",
    "music_volume": 0.15
  },
  "scenes": [
    {
      "id": 1,
      "start_sec": 0,
      "end_sec": 5,
      "type": "animated",
      "prompt_image": "descripción detallada de la imagen a generar",
      "animation": {
        "method": "video_ai",
        "motion_description": "zoom lento hacia el sujeto con partículas flotando"
      },
      "subtitle": "Texto del subtítulo para esta escena",
      "transition_in": "fade",
      "transition_out": "cut"
    },
    {
      "id": 2,
      "start_sec": 5,
      "end_sec": 10,
      "type": "static_kenburns",
      "prompt_image": "descripción de la imagen",
      "animation": {
        "method": "kenburns",
        "direction": "zoom_in_slow",
        "intensity": 0.08
      },
      "subtitle": "Otro subtítulo",
      "transition_in": "cut",
      "transition_out": "dissolve"
    }
  ],
  "overlay": {
    "enabled": true,
    "type": "animated_mask",
    "source": "overlays/grain_mask_loop.webm",
    "blend_mode": "multiply",
    "opacity": 0.3
  }
}
```

### Criterios para decidir `animated` vs `static_kenburns`:
| Criterio | → animated (video_ai) | → static_kenburns |
|---|---|---|
| Escena de apertura (hook) | ✅ | |
| Escena con acción/movimiento implícito | ✅ | |
| Escena de cierre / CTA | ✅ | |
| Escena descriptiva / paisaje / dato | | ✅ |
| Texto pesado en pantalla | | ✅ |
| Escena corta (< 3s) | | ✅ |

**Regla de oro:** Máximo 30-40% de escenas animadas con video_ai para mantener el tiempo de generación razonable.

## 3. GENERACIÓN DE ASSETS

### 3a. Imágenes (todas las escenas)
- **Modelo:** Stable Diffusion / Flux (local)
- **Resolución:** 1080x1920 (o 1536x2688 si el modelo lo permite, luego resize)
- Generar TODAS las imágenes primero (batch)

### 3b. Animación video_ai (solo escenas type=animated)
- **Modelo:** Stable Video Diffusion / AnimateDiff / CogVideoX (local)
- Input: imagen generada en 3a + motion_description
- Output: clip de 3-5 segundos
- **⚠️ Esto es lo lento (10-15 min/clip). Por eso se limita.**

### 3c. Ken Burns (escenas type=static_kenburns)
- **Sin modelo IA.** Solo ffmpeg con filtro zoompan/crop
- Direcciones: zoom_in, zoom_out, pan_left, pan_right, pan_up, pan_down
- Intensidad configurable (0.03 = sutil, 0.15 = dramático)

### 3d. Audio
- **Narración:** TTS local (Piper / Coqui / XTTS) desde narration_text
- **Música:** Archivo local del pool según music_style
- Mezcla: narración al frente, música al music_volume indicado

### 3e. Subtítulos
- Formato: word-by-word highlight (estilo CapCut/Hormozi)
- Fuente: bold, con sombra/outline, centrada parte baja
- Sincronización: desde timestamps del TTS o forced alignment (whisperx)

### 3f. Overlay / Máscara animada
Opciones:
1. **Video con alpha (WebM/MOV ProRes 4444):** Loop de textura/grain/partículas
2. **Lottie animation** renderizada a frames con lottie-renderer
3. **Shape SVG animado** renderizado frame a frame
4. **Generado por código:** Canvas/ffmpeg drawtext con movimiento paramétrico

Blend modes recomendados: `multiply`, `screen`, `overlay`
El overlay se aplica sobre la composición final, en loop.

## 4. COMPOSICIÓN (ffmpeg / MoviePy / Remotion)

### Opción A: ffmpeg puro (más rápido, menos flexible)
```bash
# Ejemplo: Ken Burns en una imagen
ffmpeg -loop 1 -i scene2.png -vf "zoompan=z='min(zoom+0.0005,1.08)':d=150:s=1080x1920:fps=30" -t 5 -c:v libx264 scene2.mp4

# Concatenar escenas
ffmpeg -f concat -safe 0 -i scenes.txt -c copy raw_video.mp4

# Añadir subtítulos
ffmpeg -i raw_video.mp4 -vf "ass=subtitles.ass" subtitled.mp4

# Añadir overlay
ffmpeg -i subtitled.mp4 -i overlay_loop.webm -filter_complex "[1:v]loop=loop=-1:size=900,setpts=N/30/TB[ov];[0:v][ov]blend=all_mode=multiply:all_opacity=0.3" final.mp4

# Añadir audio
ffmpeg -i final.mp4 -i narration.wav -i music.mp3 -filter_complex "[1:a]volume=1[narr];[2:a]volume=0.15[mus];[narr][mus]amix=inputs=2:duration=longest" output.mp4
```

### Opción B: Remotion (más control, renderizado más lento)
- Componentes React por tipo de escena
- Timeline programática desde el JSON del guión
- Mejor para subtítulos animados word-by-word

### Opción C: MoviePy (Python, buen balance)
- Composición en Python
- Más fácil de integrar con modelos locales (mismo entorno)

**Recomendación:** ffmpeg para MVP, Remotion si quieres calidad pro en subtítulos.

## 5. EXPORT
- **Formato:** MP4 (H.264, AAC)
- **Resolución:** 1080x1920
- **FPS:** 30
- **Bitrate:** 8-12 Mbps (calidad YouTube/IG)
- Thumbnail: frame del segundo 1-2 con texto overlay

## 6. PUBLICACIÓN (opcional, n8n)
- YouTube Shorts API
- Instagram Graph API (Reels)
- TikTok API
- Programación por cola (n8n workflow)

---

## Estructura de carpetas sugerida

```
video-shorts-pipeline/
├── GUION-TECNICO.md          ← este archivo
├── config.json                ← settings globales (modelos, rutas, defaults)
├── src/
│   ├── generate_script.py     ← LLM genera el JSON del guión
│   ├── generate_images.py     ← batch de imágenes con SD/Flux
│   ├── generate_video.py      ← animación IA (solo escenas animated)
│   ├── generate_kenburns.py   ← Ken Burns con ffmpeg
│   ├── generate_audio.py      ← TTS + música
│   ├── generate_subtitles.py  ← subtítulos ASS/SRT
│   ├── compose.py             ← composición final ffmpeg
│   └── publish.py             ← publicación (n8n trigger o directo)
├── overlays/
│   ├── grain_mask_loop.webm
│   ├── particles_loop.webm
│   └── light_leak_loop.webm
├── music/
│   ├── ambient_chill/
│   ├── epic_cinematic/
│   └── upbeat_tech/
├── fonts/
│   └── Montserrat-Bold.ttf
├── output/
│   └── {date}_{topic}/
│       ├── script.json
│       ├── assets/
│       ├── final.mp4
│       └── thumbnail.jpg
└── templates/
    └── subtitle_styles.ass
```

---

## Prompt para Claude Code

> "Implementa el pipeline de generación de shorts automáticos siguiendo GUION-TECNICO.md.
> Empieza por `generate_script.py` que recibe un tema como argumento y genera el JSON del guión.
> Luego `generate_images.py` que lee el JSON y genera las imágenes con Stable Diffusion (usa diffusers o ComfyUI API local).
> Después `generate_kenburns.py` para las escenas estáticas y `generate_video.py` para las animadas.
> `generate_audio.py` con Piper TTS local.
> `generate_subtitles.py` con whisperx para alineación.
> `compose.py` que junta todo con ffmpeg.
> Cada script debe ser independiente y leer/escribir en la carpeta output/{id}/."

---

## Notas
- El cuello de botella es la generación de vídeo IA (10-15 min/clip). Limitar a 2-3 clips animados por short.
- Ken Burns es instantáneo (ffmpeg). Usarlo generosamente.
- El overlay da sensación de calidad sin coste computacional.
- Los subtítulos word-by-word son lo que más engagement genera en shorts.
- Priorizar: que funcione end-to-end primero, luego pulir calidad.
