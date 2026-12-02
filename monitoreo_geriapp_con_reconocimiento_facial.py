import cv2
import numpy as np
import threading
import time
import queue
import socket
from ultralytics import YOLO
import os
from dotenv import load_dotenv
load_dotenv()
MODO_CAPTURA = os.getenv(
    "MODO_CAPTURA",
    "windows"
).strip().lower()

MODO_DOCKER = MODO_CAPTURA == "docker"

from conexion_backend import (
    enviar_evento_geriapp,
    enviar_estado_postura_geriapp,
    subir_imagen_cloudinary,
    registrar_evidencia_geriapp,
    obtener_camaras_activas,
    obtener_plantillas_faciales,
)

from reconocimiento_facial.reconocedor import ReconocedorFacial

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from transmision_livekit import TransmisionLiveKit
from receptor_frames_docker import iniciar_receptor

# ============================================================
# CAPTURA DE CÁMARAS MEDIANTE ÍNDICES DE OPENCV
# ============================================================

ANCHO_CAMARA = 640
ALTO_CAMARA = 480
FPS_CAMARA = 30

# Índices comprobados en este computador:
# 0 = cámara integrada del portátil (EXCLUIDA)
# 1 = cámara externa JALTECH 1
# 2 = cámara externa JALTECH 2
#
# La clave es el ID de cámara registrado en GerIApp.
# El valor es el índice físico que utiliza OpenCV.
INDICES_CAMARAS = {
    1: 1,
    2: 2,
}


def abrir_camara_opencv(indice):
    """Abre una cámara física usando su índice de OpenCV (Windows)."""
    indice = int(indice)

    if indice == 0:
        raise ValueError(
            "El índice 0 está reservado para la cámara integrada."
        )

    camara = cv2.VideoCapture(indice, cv2.CAP_DSHOW)

    if not camara.isOpened():
        camara.release()
        return None

    camara.set(cv2.CAP_PROP_FRAME_WIDTH, ANCHO_CAMARA)
    camara.set(cv2.CAP_PROP_FRAME_HEIGHT, ALTO_CAMARA)
    camara.set(cv2.CAP_PROP_FPS, FPS_CAMARA)

    return camara


# ============================================================
# CONFIGURACIÓN GENERAL
# ============================================================

MODELO_YOLO = "yolo11n-pose.pt"

# ============================================================
# CONFIGURACIÓN DE YOLO - DETECCIÓN DE POSTURAS
# ============================================================

# Máximo de veces por segundo que se intenta procesar YOLO
# para cada cámara. Aumentamos de 10 a 12.
FPS_YOLO = 8

# Resolución utilizada para la inferencia de YOLO.
# Reducimos de 640 a 512 para intentar mejorar la velocidad.
# Si se pierden puntos corporales, volver a 640.
TAMANO_YOLO = 512

# Confianza mínima para aceptar una persona detectada.
# 0.50 equivale al 50 %.
CONFIANZA_DETECCION = 0.50

# Confianza mínima para considerar válido un punto corporal
# como hombros, caderas, rodillas o tobillos.
CONFIANZA_MINIMA_PUNTO = 0.40

# Número de detecciones consecutivas necesarias para confirmar
# un cambio de postura.
# Antes: 8. Ahora: 5 para reducir la espera.
FRAMES_ESTABILIDAD = 5

# Número de detecciones sin persona necesarias para confirmar
# que la cámara ya no observa a nadie.
MAX_SIN_PERSONA = 25

# Confianza mínima requerida para aceptar la postura corporal.
CONFIANZA_MINIMA_CUERPO = 0.35

# Tiempo máximo permitido entre detecciones consecutivas
# para mantener la misma secuencia de estabilidad.
# Antes: 0.35 segundos. Ahora: 0.60 segundos.
# Ayuda cuando el procesamiento de las cámaras se retrasa.
INTERVALO_MAXIMO_ESTABILIDAD = 0.60

# Tiempo durante el cual se tolera perder temporalmente
# la detección del cuerpo antes de invalidar su seguimiento.
TIEMPO_MAXIMO_PERDIDA_CUERPO = 3.0

# Duración del aviso relacionado con el levantamiento.
DURACION_AVISO_LEVANTAMIENTO = 2

# Tiempo máximo durante el cual se mantiene una postura
# anterior cuando las nuevas detecciones son desconocidas.
TIEMPO_MAXIMO_DESCONOCIDO = 3.0


# ============================================================
# CONFIGURACIÓN DEL RECONOCIMIENTO FACIAL
# ============================================================

# Frecuencia objetivo de reconocimiento facial.
# Antes: 1. Ahora: 2.
# IMPORTANTE: este valor solo tendrá efecto si la función
# de reconocimiento facial realmente utiliza esta variable.
FPS_RECONOCIMIENTO_FACIAL = 2

# Similitud mínima para considerar que un rostro coincide
# con el paciente registrado.
UMBRAL_SIMILITUD_FACIAL = 0.55

# Cantidad de coincidencias faciales necesarias para
# confirmar la identidad del paciente.
COINCIDENCIAS_FACIALES_REQUERIDAS = 3

# Tiempo durante el cual se conserva la identidad del paciente
# cuando su rostro deja de ser visible temporalmente.
TIEMPO_RETENCION_IDENTIDAD = 8.0

# Diferencia mínima de similitud entre dos posibles identidades
# para evitar reconocer al paciente equivocado.
MARGEN_AMBIGUEDAD_FACIAL = 0.08


# ============================================================
# CONTROL DE AUSENCIA Y ASOCIACIÓN DEL PACIENTE
# ============================================================

# Si YOLO no detecta ninguna persona durante 2 segundos,
# se considera que la habitación quedó vacía y se inicia
# un nuevo ciclo de identificación.
TIEMPO_AUSENCIA_PARA_REINICIAR = 2.0

# Si hay personas visibles, pero ninguna puede asociarse
# con el paciente identificado durante 3 segundos,
# se invalida la asociación anterior.
TIEMPO_MAXIMO_SIN_ASOCIACION_PACIENTE = 3.0


# ============================================================
# INTERVALO DE RECONOCIMIENTO SIN IDENTIDAD
# ============================================================

# Cuando todavía no se identifica al paciente, se intenta
# reconocer su rostro aproximadamente cada 0.35 segundos.
# Se conserva este valor para no aumentar innecesariamente
# el consumo de procesamiento.
INTERVALO_RECONOCIMIENTO_SIN_IDENTIDAD = 0.35


CAMARAS_CONFIG = {}
reconocedor_facial = None

TIPO_PACIENTE_SENTADO = 2
TIPO_LEVANTAMIENTO_COMPLETO = 4


# ============================================================
# CONTROL GLOBAL Y COLA DE EVENTOS
# ============================================================

ejecutando = threading.Event()
ejecutando.set()

# Cola para eventos y evidencias.
cola_eventos = queue.Queue()

# Cola independiente para actualizar posturas.
cola_estado_postura = queue.Queue()


# ============================================================
# ESTADOS INDEPENDIENTES DE CÁMARA Y PACIENTES
# ============================================================

def crear_estado_paciente(id_paciente):
    """
    Crea un estado completamente independiente para cada paciente.
    Cada paciente conserva su propia identidad, postura,
    seguimiento corporal y ciclo de alertas.
    """

    return {
        "id_paciente": id_paciente,
        "nombre_paciente": f"Paciente {id_paciente}",

        # ----------------------------------------
        # ESTADO DE POSTURA
        # ----------------------------------------

        "postura_actual": "DESCONOCIDO",
        "postura_candidata": "DESCONOCIDO",
        "ultima_postura_valida": "DESCONOCIDO",
        "postura_anterior": "DESCONOCIDO",

        "contador_postura": 0,
        "ultimo_frame_candidato": 0.0,
        "contador_sin_persona": 0,
        "ultima_confianza": 0.0,
        "ultimo_frame_valido": time.time(),

        # ----------------------------------------
        # CONTROL DE PRESENCIA
        # ----------------------------------------

        "persona_detectada": False,
        "inicio_sin_personas": None,
        "inicio_sin_asociacion_paciente": None,

        # ----------------------------------------
        # RECONOCIMIENTO FACIAL
        # ----------------------------------------

        "ultimo_procesamiento_facial": 0.0,
        "candidato_id_paciente": None,
        "contador_coincidencias_facial": 0,
        "ultima_coincidencia_facial": 0.0,
        "ultima_similitud_facial": 0.0,

        "estado_reconocimiento_facial": "SIN INICIAR",

        "rostro_paciente_bbox": None,
        "ultima_deteccion_rostro_paciente": 0.0,

        # ----------------------------------------
        # SEGUIMIENTO CORPORAL
        # ----------------------------------------

        "bbox_cuerpo_paciente": None,
        "ultima_deteccion_cuerpo_paciente": 0.0,
        "metodo_asociacion_cuerpo": "SIN ASOCIAR",

        # ----------------------------------------
        # IDENTIFICACIÓN DEL CUERPO
        # ----------------------------------------

        "track_id": None,
        "ultimo_track_id": None,

        # ----------------------------------------
        # CONTROL DE LEVANTAMIENTOS
        # ----------------------------------------

        "levantamiento_en_proceso": False,
        "levantamiento_detectado": False,
        "tipo_alerta_levantamiento": "",

        "contador_levantamientos": 0,
        "tiempo_levantamiento": 0.0,

        # ----------------------------------------
        # CONTROL TEMPORAL
        # ----------------------------------------

        "ultimo_procesamiento": 0.0,
        "ultima_actualizacion": time.time(),

        # ----------------------------------------
        # CONTROL DE SEGURIDAD
        # ----------------------------------------

        "identidad_confirmada": False,
        "activo": True,
    }


def crear_estado():
    """
    Crea el estado general de una cámara.

    La cámara conserva sus datos de captura y transmisión,
    mientras que cada paciente tendrá su propio estado
    dentro del diccionario 'pacientes'.
    """

    return {
        # ----------------------------------------
        # INFORMACIÓN DE CÁMARA
        # ----------------------------------------

        "camara": None,
        "frame": None,
        "frame_mostrar": None,
        "frame_jpeg": None,
        "frame_seq": 0,
        "jpeg_seq": 0,
        "frame_lock": threading.Lock(),
        "activa": False,

        # ----------------------------------------
        # PACIENTES RECONOCIDOS EN ESTA CÁMARA
        # ----------------------------------------

        "pacientes": {},
        "candidatos_faciales": {},

        # ----------------------------------------
        # CONTROL GENERAL DE DETECCIONES
        # ----------------------------------------

        "persona_detectada": False,
        "inicio_sin_personas": None,
        "reinicio_por_ausencia_realizado": False,

        # ----------------------------------------
        # CONTROL DE PROCESAMIENTO
        # ----------------------------------------

        "ultimo_procesamiento": 0.0,

        # ----------------------------------------
        # COMPATIBILIDAD TEMPORAL
        # ----------------------------------------
        # Estos campos se conservarán mientras reemplazamos
        # las funciones antiguas por las nuevas versiones
        # que trabajan con estados independientes.

        "postura_actual": "DESCONOCIDO",
        "postura_candidata": "DESCONOCIDO",
        "ultima_postura_valida": "DESCONOCIDO",
        "postura_anterior": "DESCONOCIDO",

        "contador_postura": 0,
        "ultimo_frame_candidato": 0.0,
        "contador_sin_persona": 0,
        "ultima_confianza": 0.0,
        "ultimo_frame_valido": time.time(),

        "inicio_sin_asociacion_paciente": None,

        "levantamiento_en_proceso": False,
        "levantamiento_detectado": False,
        "tipo_alerta_levantamiento": "",

        "contador_levantamientos": 0,
        "tiempo_levantamiento": 0.0,

        "ultimo_procesamiento_facial": 0.0,
        "candidato_id_paciente": None,
        "contador_coincidencias_facial": 0,
        "ultima_coincidencia_facial": 0.0,
        "ultima_similitud_facial": 0.0,
        "estado_reconocimiento_facial": "SIN INICIAR",

        "rostro_paciente_bbox": None,
        "ultima_deteccion_rostro_paciente": 0.0,

        "bbox_cuerpo_paciente": None,
        "ultima_deteccion_cuerpo_paciente": 0.0,
        "metodo_asociacion_cuerpo": "SIN ASOCIAR",
    }


def obtener_estado_paciente(nombre, id_paciente):
    """
    Obtiene el estado de un paciente.
    Si todavía no existe, lo crea.
    """

    estado_camara = estados[nombre]

    pacientes = estado_camara["pacientes"]

    if id_paciente not in pacientes:

        pacientes[id_paciente] = crear_estado_paciente(
            id_paciente
        )

        print(
            f"[{nombre}] Estado independiente creado "
            f"para el paciente {id_paciente}."
        )

    return pacientes[id_paciente]


def eliminar_estado_paciente(nombre, id_paciente):
    """
    Elimina únicamente el estado del paciente indicado.
    No afecta a los demás pacientes de la cámara.
    """

    estado_camara = estados.get(nombre)

    if estado_camara is None:
        return

    pacientes = estado_camara.get("pacientes", {})

    if id_paciente in pacientes:

        del pacientes[id_paciente]

        print(
            f"[{nombre}] Estado del paciente "
            f"{id_paciente} eliminado."
        )

# ============================================================
# SERVIDOR LOCAL PARA TRANSMITIR LAS CÁMARAS
# ============================================================

HOST_VIDEO = "0.0.0.0"
PUERTO_VIDEO = 8081
FPS_STREAM_LOCAL = 20
CALIDAD_JPEG_STREAM = 60


class ServidorVideoHandler(BaseHTTPRequestHandler):
    """Entrega el último JPEG ya codificado por un hilo independiente.

    El servidor no ejecuta YOLO, no dibuja superposiciones y no codifica
    imágenes por cliente. Cada cámara mantiene un único JPEG reciente.
    """

    protocol_version = "HTTP/1.1"

    def do_GET(self):
        ruta = urlparse(self.path)

        if ruta.path != "/video":
            self.send_error(404, "Ruta no encontrada")
            return

        parametros = parse_qs(ruta.query)
        nombre = parametros.get("camara", [None])[0]

        if nombre not in estados:
            self.send_error(404, "Cámara no encontrada")
            return

        try:
            self.connection.setsockopt(
                socket.IPPROTO_TCP,
                socket.TCP_NODELAY,
                1,
            )
        except OSError:
            pass

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "multipart/x-mixed-replace; boundary=fotograma",
        )
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        ultimo_seq_enviado = -1

        try:
            while ejecutando.is_set():
                estado = estados.get(nombre)
                if estado is None:
                    break

                with estado["frame_lock"]:
                    imagen_jpg = estado.get("frame_jpeg")
                    secuencia = estado.get("jpeg_seq", 0)

                # Esperar una imagen nueva: no reenviar el mismo fotograma.
                if imagen_jpg is None or secuencia == ultimo_seq_enviado:
                    time.sleep(0.005)
                    continue

                encabezado = (
                    b"--fotograma\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(imagen_jpg)}\r\n\r\n".encode("ascii")
                )
                self.wfile.write(encabezado + imagen_jpg + b"\r\n")
                ultimo_seq_enviado = secuencia

        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def log_message(self, formato, *argumentos):
        pass



# ============================================================
# FUNCIONES PARA CALCULAR ÁNGULOS
# ============================================================

def calcular_angulo(a, b, c):
    a = np.array(a, dtype=np.float32)
    b = np.array(b, dtype=np.float32)
    c = np.array(c, dtype=np.float32)

    ba = a - b
    bc = c - b

    producto = np.dot(ba, bc)
    magnitud = np.linalg.norm(ba) * np.linalg.norm(bc)

    if magnitud == 0:
        return 0

    coseno = producto / magnitud
    coseno = np.clip(coseno, -1.0, 1.0)

    return np.degrees(np.arccos(coseno))


# ============================================================
# VALIDACIÓN DE PUNTOS DEL CUERPO
# ============================================================

def punto_visible(confianzas, indice):
    return (
        confianzas is not None
        and len(confianzas) > indice
        and float(confianzas[indice]) >= CONFIANZA_MINIMA_PUNTO
    )


def cuerpo_valido(keypoints, confianzas):
    """
    Valida hombros, caderas y al menos una pierna completa.
    Esta validación general permite continuar evaluando
    ACOSTADA y SENTADA.
    """

    if (
        keypoints is None
        or confianzas is None
        or len(keypoints) < 17
        or len(confianzas) < 17
    ):
        return False

    hombros = (
        punto_visible(confianzas, 5)
        or punto_visible(confianzas, 6)
    )

    caderas = (
        punto_visible(confianzas, 11)
        or punto_visible(confianzas, 12)
    )

    pierna_izq = all(
        punto_visible(confianzas, i)
        for i in (11, 13, 15)
    )

    pierna_der = all(
        punto_visible(confianzas, i)
        for i in (12, 14, 16)
    )

    return hombros and caderas and (
        pierna_izq or pierna_der
    )

def confianza_cuerpo(confianzas):
    """Promedio de confianza de los puntos importantes."""

    if confianzas is None or len(confianzas) < 17:
        return 0.0

    indices = [5, 6, 11, 12, 13, 14, 15, 16]

    valores = [
        float(confianzas[i])
        for i in indices
        if float(confianzas[i]) >= CONFIANZA_MINIMA_PUNTO
    ]

    return float(np.mean(valores)) if valores else 0.0


def punto_medio(puntos, confianzas, a, b):
    disponibles = []

    if punto_visible(confianzas, a):
        disponibles.append(puntos[a])

    if punto_visible(confianzas, b):
        disponibles.append(puntos[b])

    if not disponibles:
        return None

    return np.mean(disponibles, axis=0)


def angulo_respecto_vertical(origen, destino):
    """
    Devuelve:
    0 grados = segmento vertical.
    90 grados = segmento horizontal.
    """

    vector = (
        np.asarray(destino, dtype=np.float32)
        - np.asarray(origen, dtype=np.float32)
    )

    return abs(
        float(
            np.degrees(
                np.arctan2(vector[0], vector[1])
            )
        )
    )


# ============================================================
# DETECCIÓN DE POSTURAS
# ============================================================

def detectar_postura(puntos, confianzas, caja=None):
    """
    Clasifica ACOSTADA, SENTADA o DE PIE.

    La lógica geométrica se restaura a la versión anterior
    que ya funcionaba correctamente.
    """

    hombros = punto_medio(
        puntos, confianzas, 5, 6
    )

    caderas = punto_medio(
        puntos, confianzas, 11, 12
    )

    if hombros is None or caderas is None:
        return "DESCONOCIDO"

    angulo_tronco = angulo_respecto_vertical(
        hombros, caderas
    )

    angulos_rodilla = []
    angulos_pierna = []

    # Evaluar las dos piernas.
    for cadera, rodilla, tobillo in (
        (11, 13, 15),
        (12, 14, 16),
    ):

        if all(
            punto_visible(confianzas, i)
            for i in (cadera, rodilla, tobillo)
        ):

            ang_rodilla = calcular_angulo(
                puntos[cadera],
                puntos[rodilla],
                puntos[tobillo],
            )

            ang_pierna = angulo_respecto_vertical(
                puntos[cadera],
                puntos[tobillo],
            )

            angulos_rodilla.append(ang_rodilla)
            angulos_pierna.append(ang_pierna)

    # --------------------------------------------------------
    # VALIDAR PROPORCIÓN DE LA CAJA PARA DE PIE
    # --------------------------------------------------------

    caja_vertical = False

    if caja is not None:

        x1, y1, x2, y2 = map(float, caja)

        ancho = max(1.0, x2 - x1)
        alto = max(1.0, y2 - y1)

        caja_vertical = alto / ancho >= 1.15

    # --------------------------------------------------------
    # VALIDAR CUERPO COMPLETO PARA DE PIE
    # --------------------------------------------------------

    cabeza_visible = any(
        punto_visible(confianzas, i)
        for i in range(5)
    )

    cuerpo_completo = (
        cabeza_visible
        and all(
            punto_visible(confianzas, i)
            for i in (
                5, 6,
                11, 12,
                13, 14,
                15, 16,
            )
        )
    )

    # --------------------------------------------------------
    # DETECTAR DE PIE
    # --------------------------------------------------------

    if (
        cuerpo_completo
        and caja_vertical
        and len(angulos_pierna) == 2
        and len(angulos_rodilla) == 2
    ):

        ambas_piernas_verticales = all(
            angulo <= 38
            for angulo in angulos_pierna
        )

        ambas_rodillas_extendidas = all(
            angulo >= 145
            for angulo in angulos_rodilla
        )

        tronco_vertical = angulo_tronco <= 38

        if (
            tronco_vertical
            and ambas_piernas_verticales
            and ambas_rodillas_extendidas
        ):
            return "DE PIE"

    # --------------------------------------------------------
    # DETECTAR ACOSTADA
    # --------------------------------------------------------

    # Se restaura el criterio original: ángulo del tronco y
    # orientación de al menos una pierna. No se exige caja horizontal.
    if (
        angulo_tronco >= 55
        and angulos_pierna
        and max(angulos_pierna) >= 50
    ):
        return "ACOSTADA"

    # --------------------------------------------------------
    # DETECTAR SENTADA
    # --------------------------------------------------------

    if angulos_rodilla and (
        min(angulos_rodilla) < 145
        or (
            angulo_tronco >= 35
            and angulo_tronco < 75
        )
    ):
        return "SENTADA"

    return "DESCONOCIDO"

# ============================================================
# SELECCIONAR PERSONA DETECTADA
# ============================================================

def seleccionar_persona(resultado):
    """Selecciona la persona detectada con mayor área y confianza."""

    if (
        resultado.boxes is None
        or resultado.keypoints is None
    ):
        return None

    candidatos = []

    cantidad = min(
        len(resultado.boxes),
        len(resultado.keypoints),
    )

    for i in range(cantidad):

        box = resultado.boxes.xyxy[i].cpu().numpy()

        x1, y1, x2, y2 = box

        area = max(0.0, x2 - x1) * max(0.0, y2 - y1)

        conf_det = (
            float(resultado.boxes.conf[i].item())
            if resultado.boxes.conf is not None
            else 0.0
        )

        puntuacion = area * max(conf_det, 0.01)

        candidatos.append((puntuacion, i))

    if not candidatos:
        return None

    return max(
        candidatos,
        key=lambda x: x[0]
    )[1]

def seleccionar_persona_asociada(resultado, bbox_rostro):
    """
    Selecciona exclusivamente el cuerpo que contiene
    el centro del rostro del paciente reconocido.

    Si no existe una asociación única, devuelve None.
    """

    if (
        bbox_rostro is None
        or resultado.boxes is None
        or resultado.keypoints is None
    ):
        return None

    x1_rostro, y1_rostro, x2_rostro, y2_rostro = bbox_rostro

    centro_x = (x1_rostro + x2_rostro) / 2
    centro_y = (y1_rostro + y2_rostro) / 2

    candidatos = []

    cantidad = min(
        len(resultado.boxes),
        len(resultado.keypoints)
    )

    for i in range(cantidad):

        x1, y1, x2, y2 = (
            resultado.boxes.xyxy[i].cpu().numpy()
        )

        # Comprobar si el centro del rostro está
        # dentro de la detección corporal.

        if (
            x1 <= centro_x <= x2
            and y1 <= centro_y <= y2
        ):
            candidatos.append(i)

    # No existe asociación.
    if len(candidatos) == 0:
        return None

    # Asociación ambigua: no elegir arbitrariamente.
    if len(candidatos) > 1:
        return None

    return candidatos[0]


def calcular_iou(caja_a, caja_b):
    """Calcula IoU entre dos cajas [x1, y1, x2, y2]."""
    ax1, ay1, ax2, ay2 = map(float, caja_a)
    bx1, by1, bx2, by2 = map(float, caja_b)

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter

    return inter / union if union > 0 else 0.0


def seleccionar_cuerpo_por_seguimiento(resultado, estado, ahora):
    """
    Sigue el cuerpo previamente asociado al paciente cuando el rostro
    deja de verse. Usa continuidad espacial por cámara y rechaza
    asociaciones débiles o ambiguas; nunca elige simplemente el mayor cuerpo.
    """
    caja_anterior = estado.get("bbox_cuerpo_paciente")
    ultima_deteccion = estado.get("ultima_deteccion_cuerpo_paciente", 0.0)

    if (
        caja_anterior is None
        or ultima_deteccion <= 0
        or ahora - ultima_deteccion > TIEMPO_MAXIMO_PERDIDA_CUERPO
        or resultado.boxes is None
        or resultado.keypoints is None
    ):
        return None

    ax1, ay1, ax2, ay2 = map(float, caja_anterior)
    centro_anterior = np.array([(ax1 + ax2) / 2, (ay1 + ay2) / 2])
    diagonal = max(1.0, float(np.hypot(ax2 - ax1, ay2 - ay1)))

    candidatos = []
    cantidad = min(len(resultado.boxes), len(resultado.keypoints))

    for indice in range(cantidad):
        caja = resultado.boxes.xyxy[indice].cpu().numpy().astype(float)
        x1, y1, x2, y2 = caja
        centro = np.array([(x1 + x2) / 2, (y1 + y2) / 2])
        distancia = float(np.linalg.norm(centro - centro_anterior)) / diagonal
        iou = calcular_iou(caja_anterior, caja)

        # Al pasar de sentado a acostado la caja puede cambiar mucho
        # de forma y perder IoU. Permitimos mayor desplazamiento del centro,
        # pero seguimos exigiendo proximidad respecto al tamaño anterior.
        if iou < 0.01 and distancia > 0.65:
            continue

        puntuacion_distancia = max(0.0, 1.0 - distancia / 0.65)
        puntuacion = 0.45 * iou + 0.55 * puntuacion_distancia
        candidatos.append((puntuacion, indice, caja, iou, distancia))

    if not candidatos:
        return None

    candidatos.sort(key=lambda item: item[0], reverse=True)

    # Si dos personas pueden corresponder al mismo seguimiento, no adivinar.
    if len(candidatos) > 1:
        if candidatos[0][0] - candidatos[1][0] < 0.12:
            return None

    mejor = candidatos[0]
    if mejor[0] < 0.25:
        return None

    return mejor[1]

# ============================================================
# CAPTURA INDEPENDIENTE DE CADA CÁMARA
# ============================================================

def capturar_camara(nombre):

    estado = estados[nombre]
    camara = estado["camara"]

    while ejecutando.is_set():

        correcto, imagen = camara.read()

        if not correcto:

            estado["activa"] = False
            time.sleep(0.1)
            continue

        estado["activa"] = True

        with estado["frame_lock"]:
            estado["frame"] = imagen
            estado["frame_seq"] += 1


def codificar_stream_camara(nombre):
    """Diagnóstico de recepción y codificación MJPEG."""
    estado = estados[nombre]

    ultima_secuencia = -1
    ultimo_encode = 0.0
    ultimo_diagnostico = time.time()

    intervalo = 1.0 / FPS_STREAM_LOCAL

    print(f"[MJPEG-DIAGNOSTICO] Hilo iniciado: {nombre}")

    while ejecutando.is_set():

        try:
            with estado["frame_lock"]:
                secuencia = estado.get("frame_seq", 0)
                frame = estado.get("frame")

                frame_jpeg_actual = estado.get("frame_jpeg")
                jpeg_seq_actual = estado.get("jpeg_seq", 0)

                if frame is not None and secuencia != ultima_secuencia:
                    frame = frame.copy()
                else:
                    frame = None

            # Diagnóstico cada 5 segundos
            if time.time() - ultimo_diagnostico >= 5:

                print(
                    f"[MJPEG-DIAGNOSTICO] {nombre} | "
                    f"frame_seq={secuencia} | "
                    f"jpeg_seq={jpeg_seq_actual} | "
                    f"frame={'SI' if frame is not None else 'NO'} | "
                    f"jpeg={'SI' if frame_jpeg_actual is not None else 'NO'}"
                )

                ultimo_diagnostico = time.time()

            if frame is None:
                time.sleep(0.003)
                continue

            ahora = time.perf_counter()

            espera = intervalo - (ahora - ultimo_encode)

            if espera > 0:
                time.sleep(espera)

            correcto, buffer_jpg = cv2.imencode(
                ".jpg",
                frame,
                [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_JPEG_STREAM],
            )

            if correcto:

                datos_jpg = buffer_jpg.tobytes()

                with estado["frame_lock"]:
                    estado["frame_jpeg"] = datos_jpg
                    estado["jpeg_seq"] = secuencia

                ultima_secuencia = secuencia
                ultimo_encode = time.perf_counter()

            else:

                print(
                    f"[MJPEG-ERROR] No se pudo codificar "
                    f"el frame de {nombre}"
                )

                ultima_secuencia = secuencia

        except Exception as error:

            print(
                f"[MJPEG-ERROR] Error en {nombre}: {error}"
            )

            import traceback
            traceback.print_exc()

            time.sleep(1)
            
# ============================================================
# REGISTRAR EVENTO Y CONSERVAR SU IMAGEN
# ============================================================

def registrar_evento(
    nombre,
    id_paciente,
    tipo_evento,
    imagen,
    confianza=None,
):
    """
    Registra un evento asociado explícitamente a un paciente.
    Evita utilizar un ID global de paciente por cámara.
    """

    config = CAMARAS_CONFIG[nombre]

    if id_paciente is None:

        print(
            f"[{nombre}] Evento no registrado: "
            "no se proporcionó un paciente identificado."
        )

        return

    estado_paciente = estados[nombre]["pacientes"].get(
        id_paciente
    )

    if (
        estado_paciente is None
        or not estado_paciente.get("identidad_confirmada", False)
    ):

        print(
            f"[{nombre}] Evento no registrado: "
            f"el paciente {id_paciente} no tiene identidad confirmada."
        )

        return

    evento = {
        "nombre_camara": nombre,
        "id_camara": config["id_camara"],
        "id_habitacion": config["id_habitacion"],
        "id_paciente": id_paciente,
        "id_tipo_evento": tipo_evento,
        "confianza": round(
            float(
                confianza
                if confianza is not None
                else 0.0
            ) * 100,
            2,
        ),
        "imagen": imagen.copy(),
    }

    cola_eventos.put(evento)

    print(
        f"[{nombre}] Evento tipo {tipo_evento} agregado a la cola. "
        f"Paciente: {id_paciente}."
    )


# ============================================================
# ENVÍO DE EVENTOS Y EVIDENCIAS
# ============================================================

def enviar_eventos_backend():

    while True:

        evento = cola_eventos.get()

        try:

            if evento is None:
                return

            nombre = evento["nombre_camara"]

            print(
                f"[{nombre}] Enviando evento "
                f"{evento['id_tipo_evento']} a GerIApp..."
            )

            resultado = enviar_evento_geriapp(
                id_camara=evento["id_camara"],
                id_habitacion=evento["id_habitacion"],
                id_paciente=evento["id_paciente"],
                id_tipo_evento=evento["id_tipo_evento"],
                confianza=evento["confianza"],
            )

            if not resultado:

                print(
                    f"[{nombre}] No se confirmó el registro "
                    "del evento."
                )

                continue

            id_evento = (
                resultado.get("id_evento")
                or resultado.get("id")
            )

            if id_evento is None:

                print(
                    f"[{nombre}] El backend no devolvió el ID "
                    "del evento. No se registrará la evidencia."
                )

                continue

            print(
                f"[{nombre}] Evento registrado. ID: {id_evento}"
            )

            imagen_evento = evento["imagen"]

            correcto, imagen_codificada = cv2.imencode(
                ".jpg",
                imagen_evento,
                [int(cv2.IMWRITE_JPEG_QUALITY), 85],
            )

            if not correcto:

                print(
                    f"[{nombre}] No se pudo codificar la imagen."
                )

                continue

            resultado_imagen = subir_imagen_cloudinary(
                imagen_codificada.tobytes()
            )

            if not resultado_imagen:

                print(
                    f"[{nombre}] El evento existe, pero falló "
                    "la subida de la imagen."
                )

                continue

            url_imagen = resultado_imagen.get("url")
            public_id = resultado_imagen.get("public_id")

            if not url_imagen or not public_id:

                print(
                    f"[{nombre}] Faltan url o public_id "
                    "en la respuesta de Cloudinary."
                )

                continue

            evidencia = registrar_evidencia_geriapp(
                id_evento=id_evento,
                url=url_imagen,
                public_id=public_id,
            )

            if evidencia:

                print(
                    f"[{nombre}] Evidencia registrada "
                    f"para el evento {id_evento}."
                )

            else:

                print(
                    f"[{nombre}] No se confirmó el registro "
                    "de la evidencia."
                )

        except Exception as error:

            print(
                "Error procesando evento:",
                error,
            )

        finally:
            cola_eventos.task_done()

# ============================================================
# ENVÍO DE ESTADOS DE POSTURA A GERIAPP
# ============================================================

def enviar_estados_postura_backend():

    while True:

        datos = cola_estado_postura.get()

        try:

            if datos is None:
                return

            resultado = enviar_estado_postura_geriapp(
                id_camara=datos["id_camara"],
                id_habitacion=datos["id_habitacion"],
                id_paciente=datos["id_paciente"],
                postura_actual=datos["postura_actual"],
                confianza=datos["confianza"]
            )

            if resultado:

                print(
                    f"[{datos['nombre_camara']}] "
                    f"Estado de postura sincronizado. "
                    f"Paciente: {datos['id_paciente']} | "
                    f"Postura: {datos['postura_actual']}"
                )

            else:

                print(
                    f"[{datos['nombre_camara']}] "
                    f"No se pudo sincronizar la postura "
                    f"del paciente {datos['id_paciente']}."
                )

        except Exception as error:

            print(
                "[POSTURA] Error procesando actualización:",
                error
            )

        finally:

            cola_estado_postura.task_done()


# ============================================================
# RECONOCIMIENTO FACIAL POR CÁMARA
# ============================================================

def limpiar_identidad_camara(nombre, motivo, id_paciente=None):

    estado = estados[nombre]
    config = CAMARAS_CONFIG[nombre]

    # --------------------------------------------------------
    # LIMPIAR UN PACIENTE ESPECÍFICO
    # --------------------------------------------------------
    if id_paciente is not None:

        estado_paciente = estado.get("pacientes", {}).get(id_paciente)

        if estado_paciente is None:
            print(
                f"[{nombre}] No existe estado para el paciente "
                f"{id_paciente}."
            )
            return

        estado_paciente["identidad_confirmada"] = False
        estado_paciente["activo"] = False

        estado_paciente["candidato_id_paciente"] = None
        estado_paciente["contador_coincidencias_facial"] = 0
        estado_paciente["ultima_similitud_facial"] = 0.0

        estado_paciente["rostro_paciente_bbox"] = None
        estado_paciente["ultima_deteccion_rostro_paciente"] = 0.0

        estado_paciente["bbox_cuerpo_paciente"] = None
        estado_paciente["ultima_deteccion_cuerpo_paciente"] = 0.0

        estado_paciente["metodo_asociacion_cuerpo"] = "SIN ASOCIAR"

        estado_paciente["track_id"] = None
        estado_paciente["ultimo_track_id"] = None

        estado_paciente["persona_detectada"] = False
        estado_paciente["estado_reconocimiento_facial"] = motivo

        # Reiniciar el ciclo de levantamiento de este paciente.
        estado_paciente["levantamiento_en_proceso"] = False
        estado_paciente["levantamiento_detectado"] = False
        estado_paciente["tipo_alerta_levantamiento"] = ""
        estado_paciente["tiempo_levantamiento"] = 0

        # Eliminar solamente su candidato facial.
        estado["candidatos_faciales"].pop(id_paciente, None)

        print(
            f"[{nombre}] Identidad del paciente {id_paciente} "
            f"limpiada: {motivo}"
        )

        return

    # --------------------------------------------------------
    # LIMPIEZA DE CAMPOS ANTIGUOS DE LA CÁMARA
    # --------------------------------------------------------

    config["id_paciente"] = None

    estado["candidato_id_paciente"] = None
    estado["contador_coincidencias_facial"] = 0
    estado["ultima_similitud_facial"] = 0.0
    estado["estado_reconocimiento_facial"] = motivo

    estado["rostro_paciente_bbox"] = None
    estado["ultima_deteccion_rostro_paciente"] = 0.0

    estado["bbox_cuerpo_paciente"] = None
    estado["ultima_deteccion_cuerpo_paciente"] = 0.0

    estado["metodo_asociacion_cuerpo"] = "SIN ASOCIAR"

def reiniciar_ciclo_camara(nombre, motivo="AUSENCIA DE PERSONAS",
                           id_paciente=None):
    """
    Reinicia el ciclo de un paciente específico o de toda la cámara.

    Si se proporciona id_paciente, solamente se reinicia ese paciente.
    Si no se proporciona, se reinician todos los pacientes de la cámara.
    """

    estado = estados[nombre]

    # --------------------------------------------------------
    # REINICIAR UN PACIENTE ESPECÍFICO
    # --------------------------------------------------------
    if id_paciente is not None:

        estado_paciente = estado.get("pacientes", {}).get(id_paciente)

        if estado_paciente is None:
            return

        limpiar_identidad_camara(
            nombre,
            "SIN INICIAR - NUEVO CICLO",
            id_paciente
        )

        estado_paciente["postura_actual"] = "SIN PERSONA"
        estado_paciente["postura_candidata"] = "DESCONOCIDO"
        estado_paciente["ultima_postura_valida"] = "SIN PERSONA"
        estado_paciente["postura_anterior"] = "DESCONOCIDO"

        estado_paciente["contador_postura"] = 0
        estado_paciente["ultimo_frame_candidato"] = 0.0
        estado_paciente["contador_sin_persona"] = 0

        estado_paciente["ultima_confianza"] = 0.0
        estado_paciente["ultimo_frame_valido"] = time.time()

        estado_paciente["levantamiento_en_proceso"] = False
        estado_paciente["levantamiento_detectado"] = False
        estado_paciente["tipo_alerta_levantamiento"] = ""
        estado_paciente["tiempo_levantamiento"] = 0

        estado_paciente["inicio_sin_asociacion_paciente"] = None
        estado_paciente["ultima_actualizacion"] = time.time()

        print(
            f"[{nombre}] Ciclo del paciente {id_paciente} "
            f"reiniciado: {motivo}"
        )

        return

    # --------------------------------------------------------
    # REINICIAR TODA LA CÁMARA
    # --------------------------------------------------------
    limpiar_identidad_camara(
        nombre,
        "SIN INICIAR - NUEVO CICLO"
    )

    # Reiniciar el procesamiento facial de la cámara.
    estado["ultima_coincidencia_facial"] = 0.0
    estado["ultimo_procesamiento_facial"] = 0.0

    estado["ultima_similitud_facial"] = 0.0
    estado["candidato_id_paciente"] = None
    estado["contador_coincidencias_facial"] = 0

    # Limpiar candidatos faciales.
    estado["candidatos_faciales"].clear()

    # Reiniciar todos los pacientes.
    for id_actual, estado_paciente in estado.get("pacientes", {}).items():

        estado_paciente["identidad_confirmada"] = False
        estado_paciente["activo"] = False

        estado_paciente["rostro_paciente_bbox"] = None
        estado_paciente["ultima_deteccion_rostro_paciente"] = 0.0

        estado_paciente["bbox_cuerpo_paciente"] = None
        estado_paciente["ultima_deteccion_cuerpo_paciente"] = 0.0

        estado_paciente["metodo_asociacion_cuerpo"] = "SIN ASOCIAR"

        estado_paciente["track_id"] = None
        estado_paciente["ultimo_track_id"] = None

        estado_paciente["postura_actual"] = "SIN PERSONA"
        estado_paciente["postura_candidata"] = "DESCONOCIDO"
        estado_paciente["ultima_postura_valida"] = "SIN PERSONA"
        estado_paciente["postura_anterior"] = "DESCONOCIDO"

        estado_paciente["contador_postura"] = 0
        estado_paciente["ultimo_frame_candidato"] = 0.0
        estado_paciente["contador_sin_persona"] = 0

        estado_paciente["ultima_confianza"] = 0.0
        estado_paciente["ultimo_frame_valido"] = time.time()

        estado_paciente["levantamiento_en_proceso"] = False
        estado_paciente["levantamiento_detectado"] = False
        estado_paciente["tipo_alerta_levantamiento"] = ""
        estado_paciente["tiempo_levantamiento"] = 0

        estado_paciente["persona_detectada"] = False
        estado_paciente["inicio_sin_asociacion_paciente"] = None

        estado_paciente["estado_reconocimiento_facial"] = (
            "SIN PERSONA - ESPERANDO INGRESO"
        )

        estado_paciente["ultima_actualizacion"] = time.time()

    estado["persona_detectada"] = False
    estado["inicio_sin_asociacion_paciente"] = None

    print(
        f"[{nombre}] Ciclo completo de cámara reiniciado: {motivo}. "
        "Todos los pacientes deberán identificarse nuevamente."
    )

def actualizar_identidad_facial(nombre, frame):

    estado = estados[nombre]
    config = CAMARAS_CONFIG[nombre]
    inicio_ciclo = time.perf_counter()
    ahora = time.time()

    # Contadores independientes para validar cada identidad.
    candidatos = estado.setdefault("candidatos_faciales", {})

    if reconocedor_facial is None:
        estado["estado_reconocimiento_facial"] = (
            "RECONOCEDOR NO DISPONIBLE"
        )
        return

    plantillas = config.get("plantillas_faciales", [])

    if not plantillas:
        estado["estado_reconocimiento_facial"] = "SIN PLANTILLAS"
        return

    # --------------------------------------------------
    # CONTROL DE FRECUENCIA
    # --------------------------------------------------

    intervalo_facial = INTERVALO_RECONOCIMIENTO_SIN_IDENTIDAD

    if ahora - estado.get("ultimo_procesamiento_facial", 0.0) < intervalo_facial:
        return

    estado["ultimo_procesamiento_facial"] = ahora

    # --------------------------------------------------
    # CODIFICAR IMAGEN
    # --------------------------------------------------

    correcto, imagen_jpg = cv2.imencode(".jpg", frame)

    if not correcto:
        estado["estado_reconocimiento_facial"] = (
            "ERROR AL CODIFICAR IMAGEN"
        )
        return

    # --------------------------------------------------
    # DETECTAR ROSTROS
    # --------------------------------------------------

    try:
        rostros = reconocedor_facial.procesar_imagen(
            imagen_jpg.tobytes()
        )

        # Segundo intento con imagen ampliada.
        if not rostros:

            escala = 1.5

            frame_ampliado = cv2.resize(
                frame,
                None,
                fx=escala,
                fy=escala,
                interpolation=cv2.INTER_CUBIC,
            )

            correcto_ampliado, jpg_ampliado = cv2.imencode(
                ".jpg",
                frame_ampliado
            )

            if correcto_ampliado:

                rostros = reconocedor_facial.procesar_imagen(
                    jpg_ampliado.tobytes()
                ) or []

                # Regresar coordenadas al tamaño original.
                for rostro in rostros:

                    for clave in ("x", "y", "ancho", "alto"):

                        if rostro.get(clave) is not None:

                            rostro[clave] = int(
                                round(
                                    float(rostro[clave]) / escala
                                )
                            )

    except Exception as error:

        estado["estado_reconocimiento_facial"] = (
            "ERROR DE RECONOCIMIENTO"
        )

        print(
            f"[{nombre}] Error en reconocimiento facial: {error}"
        )

        return

    # --------------------------------------------------
    # SI NO HAY ROSTROS
    # --------------------------------------------------

    if not rostros:

        for id_paciente, estado_paciente in list(
            estado["pacientes"].items()
        ):

            tiempo_desde_rostro = (
                ahora
                - estado_paciente.get(
                    "ultima_coincidencia_facial",
                    0.0
                )
            )

            tiempo_desde_cuerpo = (
                ahora
                - estado_paciente.get(
                    "ultima_deteccion_cuerpo_paciente",
                    0.0
                )
            )

            cuerpo_reciente = (
                estado_paciente.get("bbox_cuerpo_paciente") is not None
                and tiempo_desde_cuerpo <= TIEMPO_MAXIMO_PERDIDA_CUERPO
            )

            identidad_vigente = (
                tiempo_desde_rostro <= TIEMPO_RETENCION_IDENTIDAD
            )

            # No utilizar coordenadas faciales antiguas.
            estado_paciente["rostro_paciente_bbox"] = None
            estado_paciente["ultima_deteccion_rostro_paciente"] = 0.0

            if cuerpo_reciente or identidad_vigente:

                estado_paciente["estado_reconocimiento_facial"] = (
                    "IDENTIDAD CONSERVADA TEMPORALMENTE"
                )

            else:

                estado_paciente["identidad_confirmada"] = False
                estado_paciente["estado_reconocimiento_facial"] = (
                    "IDENTIDAD VENCIDA"
                )

                estado_paciente["bbox_cuerpo_paciente"] = None
                estado_paciente["ultima_deteccion_cuerpo_paciente"] = 0.0
                estado_paciente["metodo_asociacion_cuerpo"] = "SIN ASOCIAR"

                print(
                    f"[{nombre}] Identidad vencida para paciente "
                    f"{id_paciente}."
                )

        estado["estado_reconocimiento_facial"] = (
            "SIN ROSTROS DETECTADOS"
        )

        return

    # --------------------------------------------------
    # COMPARAR TODOS LOS ROSTROS CON LAS PLANTILLAS
    # --------------------------------------------------

    pacientes_reconocidos = {}

    for rostro in rostros:

        embedding_capturado = np.asarray(
            rostro.get("embedding"),
            dtype=np.float32
        )

        if (
            embedding_capturado.shape != (128,)
            or not np.all(np.isfinite(embedding_capturado))
        ):
            continue

        mejores_por_paciente = {}

        for plantilla in plantillas:

            id_paciente = plantilla.get("id_paciente")

            embedding_registrado = np.asarray(
                plantilla.get("embedding"),
                dtype=np.float32
            )

            if (
                id_paciente is None
                or embedding_registrado.shape != (128,)
                or not np.all(np.isfinite(embedding_registrado))
            ):
                continue

            similitud = float(
                np.dot(
                    embedding_capturado,
                    embedding_registrado
                )
            )

            if (
                id_paciente not in mejores_por_paciente
                or similitud > mejores_por_paciente[id_paciente]
            ):

                mejores_por_paciente[id_paciente] = similitud

        if not mejores_por_paciente:
            continue

        ordenados = sorted(
            mejores_por_paciente.items(),
            key=lambda elemento: elemento[1],
            reverse=True
        )

        mejor_id, mejor_similitud = ordenados[0]

        if mejor_similitud < UMBRAL_SIMILITUD_FACIAL:
            continue

        # Descartar identificaciones ambiguas.
        if (
            len(ordenados) > 1
            and ordenados[0][1] - ordenados[1][1]
            < MARGEN_AMBIGUEDAD_FACIAL
        ):

            print(
                f"[{nombre}] Rostro "
                f"{rostro.get('indice')} ambiguo."
            )

            continue

        # Si hay varios rostros del mismo paciente,
        # conservar el de mayor similitud.
        if (
            mejor_id not in pacientes_reconocidos
            or mejor_similitud
            > pacientes_reconocidos[mejor_id]["similitud"]
        ):

            pacientes_reconocidos[mejor_id] = {
                "similitud": mejor_similitud,
                "rostro": rostro,
            }

    # --------------------------------------------------
    # VALIDAR CADA PACIENTE INDEPENDIENTEMENTE
    # --------------------------------------------------

    pacientes_confirmados_en_frame = set()

    for id_paciente, datos in pacientes_reconocidos.items():

        similitud = datos["similitud"]
        rostro = datos["rostro"]

        candidato = candidatos.setdefault(
            id_paciente,
            {
                "contador": 0,
                "ultima_coincidencia": 0.0,
                "ultima_similitud": 0.0,
            }
        )

        # Si pasó demasiado tiempo desde la última coincidencia,
        # reiniciar únicamente el contador de este paciente.
        if (
            candidato["ultima_coincidencia"] > 0
            and ahora - candidato["ultima_coincidencia"] > 2.0
        ):

            candidato["contador"] = 0

        candidato["contador"] += 1
        candidato["ultima_coincidencia"] = ahora
        candidato["ultima_similitud"] = similitud

        if (
            candidato["contador"]
            < COINCIDENCIAS_FACIALES_REQUERIDAS
        ):

            print(
                f"[{nombre}] Validando paciente {id_paciente}: "
                f"{candidato['contador']}/"
                f"{COINCIDENCIAS_FACIALES_REQUERIDAS}"
            )

            continue

        # Obtener o crear el estado individual.
        estado_paciente = obtener_estado_paciente(
            nombre,
            id_paciente
        )

        # Confirmar identidad.
        era_otro = not estado_paciente.get(
            "identidad_confirmada",
            False
        )

        # Buscar el nombre del paciente en las plantillas faciales.
        nombre_paciente = next(
            (
                plantilla.get("nombre_paciente")
                for plantilla in plantillas
                if str(plantilla.get("id_paciente")) == str(id_paciente)
                and plantilla.get("nombre_paciente")
            ),
            f"Paciente {id_paciente}"
        )

        estado_paciente["identidad_confirmada"] = True
        estado_paciente["id_paciente"] = id_paciente
        estado_paciente["nombre_paciente"] = nombre_paciente

        estado_paciente["ultima_coincidencia_facial"] = ahora
        estado_paciente["ultima_similitud_facial"] = similitud

        estado_paciente["estado_reconocimiento_facial"] = (
            "PACIENTE IDENTIFICADO"
        )

        # Guardar coordenadas del rostro.
        x = rostro.get("x")
        y = rostro.get("y")
        ancho = rostro.get("ancho")
        alto = rostro.get("alto")

        if all(
            valor is not None
            for valor in (x, y, ancho, alto)
        ):

            estado_paciente["rostro_paciente_bbox"] = (
                int(x),
                int(y),
                int(x + ancho),
                int(y + alto),
            )

            estado_paciente["ultima_deteccion_rostro_paciente"] = ahora

        else:

            estado_paciente["rostro_paciente_bbox"] = None
            estado_paciente["ultima_deteccion_rostro_paciente"] = 0.0

        pacientes_confirmados_en_frame.add(id_paciente)

        if era_otro:

            print(
                f"[{nombre}] Paciente {id_paciente} identificado. "
                f"Similitud: {similitud:.3f}"
            )

    # --------------------------------------------------
    # CONSERVAR IDENTIDADES DE PACIENTES YA CONFIRMADOS
    # --------------------------------------------------

    for id_paciente, estado_paciente in list(
        estado["pacientes"].items()
    ):

        if id_paciente in pacientes_confirmados_en_frame:
            continue

        tiempo_desde_rostro = (
            ahora
            - estado_paciente.get(
                "ultima_coincidencia_facial",
                0.0
            )
        )

        tiempo_desde_cuerpo = (
            ahora
            - estado_paciente.get(
                "ultima_deteccion_cuerpo_paciente",
                0.0
            )
        )

        cuerpo_reciente = (
            estado_paciente.get("bbox_cuerpo_paciente") is not None
            and tiempo_desde_cuerpo <= TIEMPO_MAXIMO_PERDIDA_CUERPO
        )

        identidad_vigente = (
            tiempo_desde_rostro <= TIEMPO_RETENCION_IDENTIDAD
        )

        estado_paciente["rostro_paciente_bbox"] = None
        estado_paciente["ultima_deteccion_rostro_paciente"] = 0.0

        if cuerpo_reciente or identidad_vigente:

            estado_paciente["estado_reconocimiento_facial"] = (
                "IDENTIDAD CONSERVADA TEMPORALMENTE"
            )

        else:

            estado_paciente["identidad_confirmada"] = False

            estado_paciente["estado_reconocimiento_facial"] = (
                "IDENTIDAD VENCIDA"
            )

            estado_paciente["bbox_cuerpo_paciente"] = None
            estado_paciente["ultima_deteccion_cuerpo_paciente"] = 0.0
            estado_paciente["metodo_asociacion_cuerpo"] = "SIN ASOCIAR"

    # --------------------------------------------------
    # ACTUALIZAR ESTADO GENERAL DE LA CÁMARA
    # --------------------------------------------------

    cantidad_confirmados = sum(
        1
        for paciente in estado["pacientes"].values()
        if paciente.get("identidad_confirmada", False)
    )

    if cantidad_confirmados > 1:

        estado["estado_reconocimiento_facial"] = (
            f"{cantidad_confirmados} PACIENTES IDENTIFICADOS"
        )

    elif cantidad_confirmados == 1:

        estado["estado_reconocimiento_facial"] = (
            "UN PACIENTE IDENTIFICADO"
        )

    else:

        estado["estado_reconocimiento_facial"] = (
            "BUSCANDO PACIENTES"
        )

    # Mantener compatibilidad temporal con las funciones antiguas.
    # Este campo ya no debe utilizarse para procesar varios pacientes.
    pacientes_activos = [
        id_paciente
        for id_paciente, paciente in estado["pacientes"].items()
        if paciente.get("identidad_confirmada", False)
    ]

    config["id_paciente"] = (
        pacientes_activos[0]
        if len(pacientes_activos) == 1
        else None
    )

# ============================================================
# ACTUALIZAR LA POSTURA DE UNA CÁMARA
# ============================================================


def actualizar_postura(
    nombre,
    id_paciente,
    postura_detectada,
    imagen,
    confianza=0.0,
    ):
    """
    Actualiza la postura de un paciente de forma independiente.
    Secuencia de alertas:
        ACOSTADA -> SENTADA = inicio del levantamiento.
        SENTADA -> DE PIE = levantamiento completado.
    El estado de otros pacientes no se modifica.
    """

    estado = obtener_estado_paciente(
        nombre,
        id_paciente
    )

    ahora = time.time()

    # --------------------------------------------------
    # CONTROL DE AUSENCIA
    # --------------------------------------------------

    if postura_detectada == "SIN PERSONA":

        estado["contador_sin_persona"] += 1
        estado["contador_postura"] = 0
        estado["postura_candidata"] = "SIN PERSONA"
        estado["ultimo_frame_candidato"] = ahora

        if estado["contador_sin_persona"] >= MAX_SIN_PERSONA:

            anterior = estado["ultima_postura_valida"]

            estado["postura_actual"] = "SIN PERSONA"
            estado["ultima_postura_valida"] = "SIN PERSONA"
            estado["postura_anterior"] = anterior

            estado["levantamiento_en_proceso"] = False
            estado["levantamiento_detectado"] = False
            estado["tipo_alerta_levantamiento"] = None
            estado["tiempo_levantamiento"] = None

        return

    estado["contador_sin_persona"] = 0

    # --------------------------------------------------
    # CONTROL DE POSTURA DESCONOCIDA
    # --------------------------------------------------

    if postura_detectada == "DESCONOCIDO":

        if (
            ahora - estado["ultimo_frame_valido"]
            > TIEMPO_MAXIMO_DESCONOCIDO
        ):

            estado["postura_actual"] = "DESCONOCIDO"

        estado["contador_postura"] = 0
        estado["postura_candidata"] = "DESCONOCIDO"
        estado["ultimo_frame_candidato"] = 0.0

        return

    # --------------------------------------------------
    # VALIDAR CONFIANZA
    # --------------------------------------------------

    if confianza < CONFIANZA_MINIMA_CUERPO:

        estado["contador_postura"] = 0
        estado["postura_candidata"] = "DESCONOCIDO"
        estado["ultimo_frame_candidato"] = 0.0

        return

    estado["ultimo_frame_valido"] = ahora
    estado["ultima_confianza"] = confianza

    # --------------------------------------------------
    # VALIDAR ESTABILIDAD TEMPORAL
    # --------------------------------------------------

    if (
        estado["ultimo_frame_candidato"] > 0
        and ahora - estado["ultimo_frame_candidato"]
        > INTERVALO_MAXIMO_ESTABILIDAD
    ):

        estado["contador_postura"] = 0
        estado["postura_candidata"] = "DESCONOCIDO"

    estado["ultimo_frame_candidato"] = ahora

    if postura_detectada == estado["postura_candidata"]:

        estado["contador_postura"] += 1

    else:

        estado["postura_candidata"] = postura_detectada
        estado["contador_postura"] = 1

    if estado["contador_postura"] < FRAMES_ESTABILIDAD:
        return

    # --------------------------------------------------
    # COMPROBAR SI LA POSTURA CAMBIÓ
    # --------------------------------------------------

    if postura_detectada == estado["ultima_postura_valida"]:

        estado["postura_actual"] = postura_detectada
        return

    anterior = estado["ultima_postura_valida"]

    estado["postura_anterior"] = anterior
    estado["ultima_postura_valida"] = postura_detectada
    estado["postura_actual"] = postura_detectada

    estado["contador_postura"] = 0
    estado["ultimo_frame_candidato"] = 0.0

    # --------------------------------------------------
    # SINCRONIZAR POSTURA CONFIRMADA CON GERIAPP
    # --------------------------------------------------

    config = CAMARAS_CONFIG.get(nombre)

    if config is not None:

        datos_postura = {
            "nombre_camara": nombre,
            "id_camara": config["id_camara"],
            "id_habitacion": config["id_habitacion"],
            "id_paciente": id_paciente,
            "postura_actual": {
                "ACOSTADA": "ACOSTADO",
                "SENTADA": "SENTADO",
                "DE PIE": "DE_PIE",
                "SIN PERSONA": "SIN_PERSONA",
                "DESCONOCIDO": "DESCONOCIDO",
            }.get(postura_detectada, postura_detectada),
            "confianza": confianza
        }

        cola_estado_postura.put(datos_postura)

        print(
            f"[{nombre}] Postura agregada a la cola de sincronización. "
            f"Paciente: {id_paciente} | "
            f"Postura: {postura_detectada}"
        )

    else:

        print(
            f"[{nombre}] No se pudo sincronizar la postura: "
            "no existe configuración de cámara."
        )

    # --------------------------------------------------
    # PACIENTE ACOSTADO
    # --------------------------------------------------

    if postura_detectada == "ACOSTADA":

        if estado["levantamiento_en_proceso"]:

            print(
                f"[{nombre}] Paciente {id_paciente} "
                "regresó a ACOSTADA. Levantamiento cancelado."
            )

        estado["levantamiento_en_proceso"] = False
        estado["levantamiento_detectado"] = False
        estado["tipo_alerta_levantamiento"] = None
        estado["tiempo_levantamiento"] = None

        print(
            f"[{nombre}] Paciente {id_paciente}: "
            "postura ACOSTADA confirmada. "
            "Ciclo de levantamiento reiniciado."
        )

        return

    # --------------------------------------------------
    # PRIMERA ALERTA: ACOSTADA -> SENTADA
    # --------------------------------------------------

    if anterior == "ACOSTADA" and postura_detectada == "SENTADA":

        estado["levantamiento_en_proceso"] = True
        estado["levantamiento_detectado"] = True
        estado["tipo_alerta_levantamiento"] = "INICIO"
        estado["tiempo_levantamiento"] = ahora

        registrar_evento(
            nombre,
            id_paciente,
            TIPO_PACIENTE_SENTADO,
            imagen,
            confianza
        )

        print(
            f"[{nombre}] Paciente {id_paciente}: "
            "ACOSTADA -> SENTADA. Inicio confirmado."
        )

        return

    # --------------------------------------------------
    # SEGUNDA ALERTA: SENTADA -> DE PIE
    # --------------------------------------------------

    if postura_detectada == "DE PIE":

        if (
            anterior == "SENTADA"
            and estado["levantamiento_en_proceso"]
        ):

            estado["levantamiento_en_proceso"] = False
            estado["levantamiento_detectado"] = True
            estado["tipo_alerta_levantamiento"] = "COMPLETADO"
            estado["tiempo_levantamiento"] = ahora

            estado["contador_levantamientos"] += 1

            registrar_evento(
                nombre,
                id_paciente,
                TIPO_LEVANTAMIENTO_COMPLETO,
                imagen,
                confianza,
            )

            print(
                f"[{nombre}] Paciente {id_paciente}: "
                "SENTADA -> DE PIE. Levantamiento completado."
            )

        elif anterior == "ACOSTADA":

            estado["levantamiento_en_proceso"] = False

            print(
                f"[{nombre}] Paciente {id_paciente}: "
                "ACOSTADA -> DE PIE ignorado; falta SENTADA."
            )

        else:

            estado["levantamiento_en_proceso"] = False

# ============================================================
# PROCESAR UNA IMAGEN CON YOLO POSE
# ============================================================

transmisor_livekit = None

# Los modelos y el reconocedor se comparten entre cámaras.
# Los bloqueos evitan llamadas simultáneas inseguras sobre la misma instancia.
bloqueo_modelo_yolo = threading.Lock()
bloqueo_reconocedor_facial = threading.Lock()
bloqueo_livekit = threading.Lock()


def procesar_camara(nombre, modelo):

    inicio_ciclo = time.perf_counter()

    estado = estados[nombre]
    ahora = time.time()

    # ==================================================
    # CONTROL DE FRECUENCIA
    # ==================================================

    if ahora - estado["ultimo_procesamiento"] < 1 / FPS_YOLO:
        return

    estado["ultimo_procesamiento"] = ahora

    with estado["frame_lock"]:

        if estado["frame"] is None:
            return

        frame = estado["frame"].copy()

    # ==================================================
    # MEDIR RECONOCIMIENTO FACIAL
    # ==================================================

    inicio_facial = time.perf_counter()

    with bloqueo_reconocedor_facial:
        actualizar_identidad_facial(nombre, frame)

    tiempo_facial = (
        time.perf_counter() - inicio_facial
    ) * 1000

    # ==================================================
    # DETECCIÓN YOLO POSE
    # ==================================================

    try:

        inicio_yolo = time.perf_counter()

        with bloqueo_modelo_yolo:
            resultados = modelo.predict(
                source=frame,
                verbose=False,
                conf=CONFIANZA_DETECCION,
                imgsz=TAMANO_YOLO,
            )

        tiempo_yolo = (
            time.perf_counter() - inicio_yolo
        ) * 1000

        resultado = resultados[0]

        # Mostrar el fotograma original sin cajas ni puntos de YOLO.
        # Las detecciones siguen ejecutándose y se usan para calcular
        # posturas, asociar pacientes y generar alertas.
        frame_mostrar = frame.copy()

        print(
            f"[RENDIMIENTO] {nombre} | "
            f"YOLO: {tiempo_yolo:.1f} ms | "
            f"FACIAL: {tiempo_facial:.1f} ms"
        )

    except Exception as error:

        print(
            f"[{nombre}] Error ejecutando YOLO: {error}"
        )

        return

    # ==================================================
    # VALIDAR DETECCIONES
    # ==================================================

    hay_detecciones_pose = (
        resultado is not None
        and resultado.boxes is not None
        and resultado.keypoints is not None
        and len(resultado.boxes) > 0
        and len(resultado.keypoints) > 0
    )

    estado["persona_detectada"] = bool(hay_detecciones_pose)

    pacientes = estado.get("pacientes", {})

    # Índices de cuerpos que ya fueron asignados.
    # Un mismo cuerpo no puede pertenecer a dos pacientes.
    cuerpos_asignados = set()

    pacientes_activos = [
        (id_paciente, estado_paciente)
        for id_paciente, estado_paciente in pacientes.items()
        if estado_paciente.get("identidad_confirmada", False)
    ]

    # Primero procesamos pacientes con rostro visible.
    # Después intentamos recuperar los que conservan identidad
    # mediante su seguimiento corporal.
    pacientes_activos.sort(
        key=lambda item: (
            item[1].get("rostro_paciente_bbox") is None,
            item[0]
        )
    )

    # ==================================================
    # PROCESAR CADA PACIENTE INDEPENDIENTEMENTE
    # ==================================================

    for indice_visual, (id_paciente, estado_paciente) in enumerate(pacientes_activos):

        postura_detectada = "DESCONOCIDO"
        confianza = 0.0
        indice = None
        cuerpo_validado = False

        bbox_rostro = estado_paciente.get(
            "rostro_paciente_bbox"
        )

        tiempo_rostro = estado_paciente.get(
            "ultima_deteccion_rostro_paciente",
            0.0
        )

        rostro_reciente = (
            bbox_rostro is not None
            and tiempo_rostro > 0
            and ahora - tiempo_rostro <= 2.0
        )

        print(
            f"[{nombre}] PACIENTE: {id_paciente} | "
            f"ROSTRO RECIENTE: {rostro_reciente} | "
            f"BBOX ROSTRO: {bbox_rostro} | "
            f"DETECCIONES YOLO: "
            f"{len(resultado.boxes) if hay_detecciones_pose else 0}"
        )

        # ----------------------------------------------
        # 1. ASOCIAR CUERPO MEDIANTE EL ROSTRO
        # ----------------------------------------------

        if rostro_reciente and hay_detecciones_pose:

            indice_candidato = seleccionar_persona_asociada(
                resultado,
                bbox_rostro
            )

            print(
                f"[{nombre}] PACIENTE {id_paciente} | "
                f"ASOCIACIÓN POR ROSTRO: {indice_candidato}"
            )

            if (
                indice_candidato is not None
                and indice_candidato not in cuerpos_asignados
            ):

                indice = indice_candidato

                estado_paciente["metodo_asociacion_cuerpo"] = (
                    "ROSTRO"
                )

        # ----------------------------------------------
        # 2. RECUPERAR CUERPO MEDIANTE SEGUIMIENTO
        # ----------------------------------------------

        if (
            indice is None
            and not rostro_reciente
            and hay_detecciones_pose
        ):

            indice_candidato = seleccionar_cuerpo_por_seguimiento(
                resultado,
                estado_paciente,
                ahora
            )

            print(
                f"[{nombre}] PACIENTE {id_paciente} | "
                f"ASOCIACIÓN POR SEGUIMIENTO: {indice_candidato}"
            )

            if (
                indice_candidato is not None
                and indice_candidato not in cuerpos_asignados
            ):

                indice = indice_candidato

                estado_paciente["metodo_asociacion_cuerpo"] = (
                    "SEGUIMIENTO CORPORAL"
                )

        # ----------------------------------------------
        # 3. PROCESAR EL CUERPO ASIGNADO
        # ----------------------------------------------

        print(
            f"[{nombre}] PACIENTE {id_paciente} | "
            f"CUERPO ASOCIADO: {indice} | "
            f"MÉTODO: {estado_paciente.get('metodo_asociacion_cuerpo')}"
        )

        if indice is not None:

            cuerpos_asignados.add(indice)

            # El paciente volvió a tener un cuerpo asociado.
            estado_paciente["inicio_sin_asociacion_paciente"] = None

            puntos = (
                resultado.keypoints.xy[indice]
                .cpu()
                .numpy()
            )

            confianzas = (
                resultado.keypoints.conf[indice].cpu().numpy()
                if resultado.keypoints.conf is not None
                else None
            )

            caja_persona = (
                resultado.boxes.xyxy[indice]
                .cpu()
                .numpy()
            )

            # Se conserva el cálculo original de confianza corporal.
            # El filtro por puntos visibles ya exige una confianza mínima
            # de CONFIANZA_MINIMA_PUNTO para las articulaciones utilizadas.
            confianza = confianza_cuerpo(confianzas)

            cuerpo_validado = (
                cuerpo_valido(puntos, confianzas)
                and confianza >= CONFIANZA_MINIMA_CUERPO
            )

            if cuerpo_validado:

                print(
                    f"[{nombre}] PACIENTE {id_paciente} | "
                    f"CUERPO VÁLIDO: {cuerpo_valido(puntos, confianzas)} | "
                    f"CONFIANZA: {confianza:.3f}"
                )

                postura_detectada = detectar_postura(
                    puntos,
                    confianzas,
                    caja_persona
                )

                print(
                    f"[{nombre}] PACIENTE {id_paciente} | "
                    f"POSTURA DETECTADA: {postura_detectada} | "
                    f"CONFIANZA: {confianza:.3f} | "
                    f"ASOCIACIÓN: "
                    f"{estado_paciente.get('metodo_asociacion_cuerpo')}"
                )

                estado_paciente["bbox_cuerpo_paciente"] = tuple(
                    float(valor)
                    for valor in caja_persona
                )

                estado_paciente[
                    "ultima_deteccion_cuerpo_paciente"
                ] = ahora

                estado_paciente["persona_detectada"] = True

                estado_paciente["ultima_actualizacion"] = ahora

            else:

                postura_detectada = "DESCONOCIDO"

                print(
                    f"[{nombre}] PACIENTE {id_paciente} | "
                    f"CUERPO NO VÁLIDO | "
                    f"CONFIANZA: {confianza:.3f} | "
                    f"UMBRAL: {CONFIANZA_MINIMA_CUERPO:.3f} | "
                    f"CUERPO_VALIDO: "
                    f"{cuerpo_valido(puntos, confianzas)}"
                )

        else:

            estado_paciente["persona_detectada"] = False

            print(
                f"[{nombre}] PACIENTE {id_paciente} | "
                f"NO SE ASOCIÓ NINGÚN CUERPO | "
                f"ROSTRO_RECIENTE: {rostro_reciente} | "
                f"MÉTODO: "
                f"{estado_paciente.get('metodo_asociacion_cuerpo')}"
            )

            # No borrar inmediatamente la referencia corporal.
            # Se conserva para intentar recuperar el seguimiento.
            if (
                ahora
                - estado_paciente.get(
                    "ultima_deteccion_cuerpo_paciente",
                    0.0
                )
                > TIEMPO_MAXIMO_PERDIDA_CUERPO
            ):

                estado_paciente["bbox_cuerpo_paciente"] = None

                estado_paciente[
                    "ultima_deteccion_cuerpo_paciente"
                ] = 0.0

                estado_paciente["metodo_asociacion_cuerpo"] = (
                    "SIN ASOCIAR"
                )

        # ----------------------------------------------
        # 4. ACTUALIZAR POSTURA DEL PACIENTE
        # ----------------------------------------------

        if indice is not None:

            actualizar_postura(
                nombre,
                id_paciente,
                postura_detectada,
                frame,
                confianza,
            )

        # ----------------------------------------------
        # 5. CONTROLAR DURACIÓN DE LA ALERTA
        # ----------------------------------------------

        if (
            estado_paciente.get("levantamiento_detectado", False)
            and ahora - estado_paciente.get(
                "tiempo_levantamiento",
                0.0
            ) >= DURACION_AVISO_LEVANTAMIENTO
        ):

            estado_paciente["levantamiento_detectado"] = False
            estado_paciente["tipo_alerta_levantamiento"] = ""

        # ----------------------------------------------
        # 6. DIBUJAR INFORMACIÓN DEL PACIENTE
        # ----------------------------------------------

        caja = estado_paciente.get("bbox_cuerpo_paciente")

        # Color según el estado de la alerta.
        if estado_paciente.get("levantamiento_detectado", False):
            color = (0, 0, 255)

        elif estado_paciente.get("levantamiento_en_proceso", False):
            color = (0, 165, 255)

        else:
            color = (0, 255, 0)

        # Obtener el estado de la alerta.
        if estado_paciente.get("levantamiento_detectado", False):

            texto_alerta = estado_paciente.get(
                "tipo_alerta_levantamiento",
                "ALERTA"
            )

        elif estado_paciente.get("levantamiento_en_proceso", False):

            texto_alerta = "LEVANTAMIENTO EN PROCESO"

        else:

            texto_alerta = "SIN ALERTA"

        # Información permanente del paciente.
        nombre_paciente = estado_paciente.get(
            "nombre_paciente",
            f"Paciente {id_paciente}"
        )

        # --------------------------------------------------
        # MENSAJES SIMPLES SOBRE EL VIDEO (SOLO VISUAL)
        # Se conserva intacta la lógica de reconocimiento y detección.
        # --------------------------------------------------

        texto_postura = (
            postura_detectada if cuerpo_validado else "SIN PERSONA"
        )

        lineas_paciente = [
            nombre_paciente,
            f"POSTURA: {texto_postura}",
            texto_alerta,
        ]

        x_texto = 20
        y_texto = 95 + (indice_visual * 95)

        for numero_linea, linea in enumerate(lineas_paciente):

            color_linea = color

            if "ALERTA" in linea and "SIN ALERTA" not in linea:
                color_linea = (0, 0, 255)

            elif "SIN ALERTA" in linea:
                color_linea = (0, 255, 0)

            cv2.putText(
                frame_mostrar,
                linea,
                (x_texto, y_texto + (numero_linea * 28)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                color_linea,
                2,
                cv2.LINE_AA
            )

    # ==================================================
    # CONTROL DE PACIENTES SIN DETECCIONES
    # ==================================================

    if not hay_detecciones_pose:

        for indice_visual, (id_paciente, estado_paciente) in enumerate(pacientes_activos):

            estado_paciente["persona_detectada"] = False

            tiempo_sin_cuerpo = (
                ahora
                - estado_paciente.get(
                    "ultima_deteccion_cuerpo_paciente",
                    0.0
                )
            )

            if tiempo_sin_cuerpo > TIEMPO_MAXIMO_PERDIDA_CUERPO:

                estado_paciente["bbox_cuerpo_paciente"] = None

                estado_paciente[
                    "ultima_deteccion_cuerpo_paciente"
                ] = 0.0

                estado_paciente["metodo_asociacion_cuerpo"] = (
                    "SIN DETECCIONES YOLO"
                )

    # ==================================================
    # CONTROL DE AUSENCIA INDIVIDUAL POR PACIENTE
    # ==================================================

    for id_paciente, estado_paciente in list(
        estado.get("pacientes", {}).items()
    ):

        # Si el paciente todavía está identificado,
        # no reiniciamos su ciclo.
        if estado_paciente.get("identidad_confirmada", False):

            estado_paciente[
                "inicio_sin_asociacion_paciente"
            ] = None

            continue

        # Comprobar si todavía existe una detección corporal reciente.
        ultima_deteccion_cuerpo = estado_paciente.get(
            "ultima_deteccion_cuerpo_paciente",
            0.0
        )

        cuerpo_reciente = (
            ultima_deteccion_cuerpo > 0
            and ahora - ultima_deteccion_cuerpo
            <= TIEMPO_MAXIMO_PERDIDA_CUERPO
        )

        # Comprobar si el rostro todavía tiene una coincidencia reciente.
        ultima_coincidencia = estado_paciente.get(
            "ultima_coincidencia_facial",
            0.0
        )

        rostro_reciente = (
            ultima_coincidencia > 0
            and ahora - ultima_coincidencia
            <= TIEMPO_RETENCION_IDENTIDAD
        )

        # Si todavía hay cuerpo o rostro reciente,
        # no se considera una ausencia definitiva.
        if cuerpo_reciente or rostro_reciente:

            estado_paciente[
                "inicio_sin_asociacion_paciente"
            ] = None

            continue

        # Iniciar el temporizador individual.
        if estado_paciente.get(
            "inicio_sin_asociacion_paciente"
        ) is None:

            estado_paciente[
                "inicio_sin_asociacion_paciente"
            ] = ahora

            continue

        tiempo_sin_asociacion = (
            ahora
            - estado_paciente[
                "inicio_sin_asociacion_paciente"
            ]
        )

        # Reiniciar únicamente el ciclo de este paciente.
        if (
            tiempo_sin_asociacion
            >= TIEMPO_MAXIMO_SIN_ASOCIACION_PACIENTE
        ):

            reiniciar_ciclo_camara(
                nombre,
                motivo=(
                    "IDENTIDAD VENCIDA Y "
                    "SIN CUERPO ASOCIADO"
                ),
                id_paciente=id_paciente
            )

    # ==================================================
    # INFORMACIÓN GENERAL DE LA CÁMARA
    # ==================================================

    cantidad_pacientes = len(pacientes_activos)

    cv2.putText(
        frame_mostrar,
        f"{nombre} | ID CAMARA: "
        f"{CAMARAS_CONFIG[nombre]['id_camara']}",
        (20, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (0, 255, 0),
        2,
        cv2.LINE_AA
    )

    cv2.putText(
        frame_mostrar,
        f"PACIENTES IDENTIFICADOS: {cantidad_pacientes}",
        (20, 60),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.60,
        (255, 255, 0),
        2,
        cv2.LINE_AA
    )

    # ==================================================
    # GUARDAR FOTOGRAMA PROCESADO
    # ==================================================

    with estado["frame_lock"]:
        estado["frame_mostrar"] = frame_mostrar.copy()

    # ==================================================
    # PUBLICAR FOTOGRAMA EN LIVEKIT
    # ==================================================

    if transmisor_livekit is not None:

        with bloqueo_livekit:
            transmisor_livekit.publicar_frame(
                CAMARAS_CONFIG[nombre]["id_camara"],
                frame_mostrar,
            )

    # ==================================================
    # MEDIR TIEMPO TOTAL DEL CICLO
    # ==================================================

    tiempo_total = (
        time.perf_counter() - inicio_ciclo
    ) * 1000

    print(
        f"[CICLO] {nombre} | TOTAL: {tiempo_total:.1f} ms"
    )

    # Las ventanas OpenCV se actualizan desde el hilo principal.
    # Este hilo solo publica el fotograma procesado en el estado.

def hilo_procesamiento_camara(nombre, modelo):
    """Procesa continuamente la cámara indicada en un hilo independiente."""
    print(f"[HILO] Procesamiento iniciado para {nombre}")

    while ejecutando.is_set():
        try:
            procesar_camara(nombre, modelo)
        except Exception as error:
            print(f"[{nombre}] Error en hilo de procesamiento: {error}")
            time.sleep(0.05)

        # Evita un bucle ocupado cuando todavía no corresponde inferir.
        time.sleep(0.002)

    print(f"[HILO] Procesamiento detenido para {nombre}")


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================

def main():

    global transmisor_livekit
    global reconocedor_facial
    global estados

   
    hilos_captura = []
    hilos_stream = []
    hilos_procesamiento = []

    hilo_backend = None
    hilo_posturas = None

    servidor_receptor = None
    hilo_receptor = None

    # Estados compartidos por todas las cámaras.
    estados = {}

    try:

        print("=" * 55)

        print(
            "GERIAPP - YOLO POSE: "
            "ACOSTADA / SENTADA / DE PIE"
        )

        print("=" * 55)

        # ----------------------------------------------------
        # CONSULTAR CÁMARAS ACTIVAS
        # ----------------------------------------------------

        print(
            "\nConsultando cámaras activas en GerIApp..."
        )

        camaras_backend = obtener_camaras_activas()

        if not camaras_backend:

            raise RuntimeError(
                "GerIApp no tiene cámaras activas para procesar."
            )

        CAMARAS_CONFIG.clear()

        camaras_validas = [
            camara
            for camara in camaras_backend
            if camara.get("estado") is True
            and camara.get("id_habitacion") is not None
        ]

        print("\nAsignación de cámaras físicas:")
        print("- OpenCV índice 0: cámara integrada EXCLUIDA")
        print("- OpenCV índice 1: cámara externa JALTECH 1")
        print("- OpenCV índice 2: cámara externa JALTECH 2")

        # ----------------------------------------------------
        # INICIALIZAR RECONOCIMIENTO FACIAL
        # ----------------------------------------------------

        try:
            print("\\nInicializando YuNet y SFace...")
            reconocedor_facial = ReconocedorFacial()
            print("[Facial] YuNet y SFace inicializados correctamente.")
        except Exception as error:
            reconocedor_facial = None
            print(
                "[Facial] No se pudo inicializar el reconocedor. "
                "YOLO continuará, pero no se asociarán pacientes:",
                error
            )

        
        # ----------------------------------------------------
        # CONFIGURAR CÁMARAS
        # ----------------------------------------------------

        for camara_api in camaras_validas:

            id_camara = camara_api.get("id_camara")
            id_habitacion = camara_api.get("id_habitacion")

            try:
                id_camara_int = int(id_camara)

            except (TypeError, ValueError):

                print(
                    f"[AVISO] ID de cámara inválido: {id_camara}"
                )
                continue

            nombre = (
                camara_api.get("nombre")
                or f"Cámara {id_camara}"
            )

            # ----------------------------------------------------
            # CONFIGURACIÓN SEGÚN EL ENTORNO
            # ----------------------------------------------------

            indice_opencv = None

            if not MODO_DOCKER:

                # En Windows sí necesitamos el índice físico.
                indice_opencv = INDICES_CAMARAS.get(id_camara_int)

                if indice_opencv is None:
                    print(
                        f"[AVISO] Cámara GerIApp {id_camara}: "
                        "no tiene índice OpenCV configurado."
                    )
                    continue

                # Comprobar que la cámara física esté disponible.
                prueba = abrir_camara_opencv(indice_opencv)

                disponible = False

                if prueba is not None:
                    try:
                        correcto, frame_prueba = prueba.read()

                        disponible = (
                            correcto and frame_prueba is not None
                        )

                    finally:
                        prueba.release()

                if not disponible:
                    print(
                        f"[AVISO] Cámara GerIApp {id_camara}: "
                        f"OpenCV índice {indice_opencv} "
                        "no entregó una imagen."
                    )
                    continue

            else:
                print(
                    f"[DOCKER] Cámara GerIApp {id_camara} "
                    "configurada para recibir imágenes desde Windows."
                )

            plantillas_faciales = []

            if reconocedor_facial is not None:

                try:
                    plantillas_faciales = obtener_plantillas_faciales(
                        id_camara_int
                    )

                except Exception as error:

                    print(
                        f"[{nombre}] No se pudieron obtener las plantillas "
                        f"faciales. Los eventos no se asociarán a pacientes: "
                        f"{error}"
                    )

            CAMARAS_CONFIG[nombre] = {

                "indice_opencv": indice_opencv,
                "id_camara": id_camara,
                "id_habitacion": id_habitacion,

                "id_paciente": None,
                "plantillas_faciales": plantillas_faciales,

            }

            print(
                f"[CONFIG] {nombre} | "
                f"GerIApp ID: {id_camara} | "
                f"OpenCV índice: {indice_opencv} | "
                f"Habitación: {id_habitacion} | "
                f"Plantillas faciales: {len(plantillas_faciales)} | "
                f"Modo: {MODO_CAPTURA.upper()}"
            )

            if not plantillas_faciales:

                print(
                    f"[AVISO] {nombre}: no hay plantillas faciales "
                    "disponibles. YOLO funcionará, pero no se asociarán "
                    "eventos a pacientes."
                )


        if not CAMARAS_CONFIG:

            raise RuntimeError(
                "No se encontraron cámaras externas configurables."
            )

        # ----------------------------------------------------
        # CREAR ESTADOS
        # ----------------------------------------------------

        estados.clear()

        estados.update({
            nombre: crear_estado()
            for nombre in CAMARAS_CONFIG
        })

        # ----------------------------------------------------
        # INICIAR SERVIDOR LOCAL DE VIDEO
        # ----------------------------------------------------

        servidor_video = ThreadingHTTPServer(
            (HOST_VIDEO, PUERTO_VIDEO),
            ServidorVideoHandler,
        )

        hilo_video = threading.Thread(
            target=servidor_video.serve_forever,
            daemon=True,
        )

        hilo_video.start()

        print(
            f"\nServidor de video local iniciado en "
            f"http://{HOST_VIDEO}:{PUERTO_VIDEO}"
        )

        print("\nCámaras configuradas para YOLO:")

        for nombre, config in CAMARAS_CONFIG.items():

            print(
                f"- {nombre} | "
                f"GerIApp ID: {config['id_camara']} | "
                f"Habitación: {config['id_habitacion']} | "
                f"Paciente inicial: NO IDENTIFICADO | "
                f"Plantillas: {len(config['plantillas_faciales'])} | "
                f"OpenCV índice: {config['indice_opencv']}"
            )

        # ----------------------------------------------------
        # ABRIR CÁMARAS O ESPERAR FOTOGRAMAS DE WINDOWS
        # ----------------------------------------------------

        if MODO_DOCKER:

            print("\n[MODO DOCKER] Esperando cámaras desde Windows...")

            servidor_receptor, hilo_receptor = iniciar_receptor(
                estados,
                CAMARAS_CONFIG,
                host="0.0.0.0",
                puerto=8000,
            )

            activas = list(CAMARAS_CONFIG.keys())

            print(
                "[DOCKER] Receptor HTTP iniciado en "
                "0.0.0.0:8000"
            )

            print(
                "[DOCKER] Esperando el primer fotograma "
                "de cada cámara..."
            )

            inicio_espera = time.time()
            tiempo_maximo_espera = None

            while ejecutando.is_set():

                camaras_con_frame = []

                for nombre in activas:

                    estado = estados[nombre]

                    with estado["frame_lock"]:

                        tiene_frame = (
                            estado.get("frame") is not None
                            and estado.get("frame_seq", 0) > 0
                        )

                    if tiene_frame:
                        camaras_con_frame.append(nombre)

                # Continuar cuando todas las cámaras hayan enviado
                # al menos un fotograma.
                if len(camaras_con_frame) == len(activas):
                    break

                # None significa que no existe límite de espera.
                if tiempo_maximo_espera is not None:

                    tiempo_transcurrido = time.time() - inicio_espera

                    if tiempo_transcurrido >= tiempo_maximo_espera:
                        print(
                            "[AVISO] Tiempo de espera agotado. "
                            "Se continuará con las cámaras disponibles."
                        )
                        break

                time.sleep(0.2)

            if not ejecutando.is_set():
                raise RuntimeError(
                    "El proceso se detuvo antes de recibir las cámaras."
                )

            activas = camaras_con_frame

            if not activas:
                raise RuntimeError(
                    "Ninguna cámara envió imágenes."
                )

            print(
                f"[DOCKER] Cámaras recibiendo imágenes: "
                f"{len(activas)} de {len(CAMARAS_CONFIG)}"
            )

            for nombre in CAMARAS_CONFIG:

                if nombre not in activas:
                    print(
                        f"[AVISO] {nombre} no está enviando imágenes "
                        "y no será procesada."
                    )

        else:

            print("\n[MODO WINDOWS] Abriendo cámaras físicas...")

            for nombre, config in CAMARAS_CONFIG.items():

                indice_opencv = config["indice_opencv"]

                camara = abrir_camara_opencv(indice_opencv)

                if camara is None:

                    print(
                        f"[{nombre}] No se pudo abrir "
                        f"OpenCV índice {indice_opencv}."
                    )
                    continue

                correcto, primer_frame = camara.read()

                if not correcto or primer_frame is None:

                    camara.release()

                    print(
                        f"[{nombre}] La cámara abrió, "
                        "pero no entregó imágenes."
                    )
                    continue

                estados[nombre]["camara"] = camara
                estados[nombre]["frame"] = primer_frame.copy()
                estados[nombre]["frame_seq"] = 1
                estados[nombre]["activa"] = True

                print(
                    f"[{nombre}] Conectada | "
                    f"OpenCV índice {indice_opencv}"
                )

            activas = [
                nombre
                for nombre in CAMARAS_CONFIG
                if estados[nombre]["camara"] is not None
            ]

        if not activas:

            raise RuntimeError(
                "No hay cámaras disponibles para procesar."
            )
        
        # ----------------------------------------------------
        # CARGAR YOLO
        # ----------------------------------------------------

        print("\nCargando YOLO Pose...")

        modelo = YOLO(MODELO_YOLO)

        print(
            "YOLO Pose cargado correctamente."
        )

        # ----------------------------------------------------
        # INICIAR LIVEKIT
        # ----------------------------------------------------

        transmisor_livekit = TransmisionLiveKit()

        for nombre in activas:

            config = CAMARAS_CONFIG[nombre]

            transmisor_livekit.iniciar_camara(
                config["id_camara"],
                config["id_habitacion"],
            )

        print(
            "[LiveKit] Todas las cámaras activas están conectadas."
        )

                # ----------------------------------------------------
        # INICIAR HILOS DE CAPTURA Y STREAM
        # ----------------------------------------------------

        for nombre in activas:

            # En Windows se capturan directamente las cámaras.
            # En Docker los fotogramas llegan por HTTP.

            if not MODO_DOCKER:

                hilo = threading.Thread(
                    target=capturar_camara,
                    args=(nombre,),
                    name=f"Captura-{nombre}",
                    daemon=True,
                )

                hilo.start()
                hilos_captura.append(hilo)

            # En ambos modos se codifica el stream MJPEG.

            hilo_stream = threading.Thread(
                target=codificar_stream_camara,
                args=(nombre,),
                name=f"MJPEG-{nombre}",
                daemon=True,
            )

            hilo_stream.start()
            hilos_stream.append(hilo_stream)

        print(
            "[CAPTURA] "
            + (
                "Recibiendo fotogramas desde Windows."
                if MODO_DOCKER
                else "Captura directa desde cámaras OpenCV."
            )
        )

        print(
            f"[MJPEG] Stream local activo: "
            f"hasta {FPS_STREAM_LOCAL} FPS."
        )

        # ----------------------------------------------------
        # INICIAR HILO DEL BACKEND
        # ----------------------------------------------------

        hilo_backend = threading.Thread(
            target=enviar_eventos_backend,
            daemon=True,
        )

        hilo_backend.start()

        hilo_posturas = threading.Thread(
            target=enviar_estados_postura_backend,
            daemon=True,
        )

        hilo_posturas.start()

        print(
            "\nDetección iniciada sin delimitar la cama. "
            "Presiona Q para salir."
        )

        # ----------------------------------------------------
        # INICIAR UN HILO DE PROCESAMIENTO POR CÁMARA
        # ----------------------------------------------------

        for nombre in activas:
            hilo_procesamiento = threading.Thread(
                target=hilo_procesamiento_camara,
                args=(nombre, modelo),
                name=f"Procesamiento-{nombre}",
                daemon=True,
            )
            hilo_procesamiento.start()
            hilos_procesamiento.append(hilo_procesamiento)

        print(
            f"[PROCESAMIENTO] {len(hilos_procesamiento)} hilo(s) "
            "independiente(s), uno por cámara."
        )

        # ----------------------------------------------------
        # BUCLE PRINCIPAL
        # ----------------------------------------------------

        if MODO_DOCKER:

            print(
                "[DOCKER] Procesamiento activo. "
                "Presiona Ctrl+C para detener."
            )

            while ejecutando.is_set():
                time.sleep(0.5)

        else:

            print(
                "[WINDOWS] Procesamiento activo. "
                "Presiona Q para salir."
            )

            while ejecutando.is_set():

                for nombre in activas:

                    estado = estados[nombre]

                    with estado["frame_lock"]:

                        frame_ventana = estado.get("frame_mostrar")

                        if frame_ventana is not None:
                            frame_ventana = frame_ventana.copy()

                    if frame_ventana is not None:

                        cv2.imshow(
                            nombre,
                            frame_ventana
                        )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

                time.sleep(0.005)

    finally:

        ejecutando.clear()

        # ----------------------------------------------------
        # CERRAR LIVEKIT
        # ----------------------------------------------------

        if transmisor_livekit is not None:

            try:

                transmisor_livekit.cerrar()

            except Exception as error:

                print(
                    f"[LiveKit] Error al cerrar: {error}"
                )

        # ----------------------------------------------------
        # CERRAR SERVIDOR DE VIDEO
        # ----------------------------------------------------

        if "servidor_video" in locals():

            servidor_video.shutdown()
            servidor_video.server_close()

        if "hilo_video" in locals():

            hilo_video.join(timeout=3)

        # ----------------------------------------------------
        # CERRAR RECEPTOR DE FOTOGRAMAS DOCKER
        # ----------------------------------------------------

        if servidor_receptor is not None:

            try:

                servidor_receptor.shutdown()
                servidor_receptor.server_close()

                print(
                    "[DOCKER] Receptor HTTP cerrado."
                )

            except Exception as error:

                print(
                    f"[DOCKER] Error cerrando receptor: {error}"
                )

        if hilo_receptor is not None:

            hilo_receptor.join(timeout=3)


        # ----------------------------------------------------
        # ESPERAR A QUE TERMINEN LOS HILOS DE PROCESAMIENTO
        # ----------------------------------------------------

        for hilo in hilos_procesamiento:
            hilo.join(timeout=5)

        # ----------------------------------------------------
        # LIBERAR CÁMARAS
        # ----------------------------------------------------

        for estado in estados.values():

            camara = estado.get("camara")

            if camara is not None:

                try:
                    camara.release()

                except Exception as error:

                    print(
                        f"[AVISO] Error liberando cámara: {error}"
                    )

        # ----------------------------------------------------
        # CERRAR HILOS
        # ----------------------------------------------------

        for hilo in hilos_captura:
            hilo.join(timeout=3)

        for hilo in hilos_stream:
            hilo.join(timeout=3)

                # ----------------------------------------------------
        # CERRAR COLAS Y ESPERAR HILOS DEL BACKEND
        # ----------------------------------------------------

        if hilo_backend is not None:

            cola_eventos.put(None)

            hilo_backend.join(timeout=30)

            if hilo_backend.is_alive():

                print(
                    "Advertencia: el hilo del backend "
                    "sigue activo."
                )

        if hilo_posturas is not None:

            cola_estado_postura.put(None)

            hilo_posturas.join(timeout=30)

            if hilo_posturas.is_alive():

                print(
                    "Advertencia: el hilo de sincronización "
                    "de posturas sigue activo."
                )

        # ----------------------------------------------------
        # CERRAR VENTANAS OPENCV
        # ----------------------------------------------------

        if not MODO_DOCKER:

            cv2.destroyAllWindows()
        print(
            "\nPrograma detenido."
        )

        for nombre, estado in estados.items():

            print(
                f"{nombre}: levantamientos detectados = "
                f"{estado.get('contador_levantamientos', 0)}"
            )


if __name__ == "__main__":
    main()
