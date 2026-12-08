import {
    createBot,
    createProvider,
    createFlow,
    addKeyword,
    EVENTS
} from '@builderbot/bot'

import { MemoryDB as Database } from '@builderbot/bot'
import { MetaProvider as Provider } from '@builderbot/provider-meta'
import dotenv from 'dotenv'

dotenv.config({ path: '../.env' })

const PORT = Number(process.env.PORT ?? 3008)

const WEBHOOK_N8N = process.env.BUILDERBOT_N8N_WEBHOOK_URL
const API_KEY_N8N = process.env.BUILDERBOT_N8N_API_KEY

/**
 * Obtiene una extensión a partir del MIME type.
 */
const obtenerExtension = (mimeType: string): string => {
    const extensiones: Record<string, string> = {
        'image/jpeg': 'jpg',
        'image/jpg': 'jpg',
        'image/png': 'png',
        'image/webp': 'webp',
        'image/gif': 'gif',
        'application/pdf': 'pdf',
        'video/mp4': 'mp4',
        'video/3gpp': '3gp'
    }

    return extensiones[mimeType.toLowerCase()] || 'bin'
}

/**
 * Envía el mensaje recibido a n8n.
 *
 * Texto: JSON.
 * Imágenes, videos y documentos: multipart/form-data.
 */
const enviarMensajeAN8N = async (
    ctx: any,
    { flowDynamic, provider }: any
) => {
    try {
        if (!WEBHOOK_N8N || !API_KEY_N8N) {
            throw new Error('Faltan las variables de conexión con n8n.')
        }

        const tipo = String(ctx.type || ctx.contentType || 'text')

        const urlMedia =
            ctx.url ||
            ctx.fileData?.url ||
            ctx.raw?.image?.url ||
            ctx.raw?.document?.url ||
            ctx.raw?.video?.url ||
            null

        const payload = {
            telefono_remitente: String(ctx.from || ''),

            mensaje: tipo === 'text'
                ? String(ctx.body || '')
                : String(
                    ctx.caption ||
                    ctx.raw?.image?.caption ||
                    ctx.raw?.document?.caption ||
                    ctx.raw?.video?.caption ||
                    ''
                ),

            tipo_mensaje: tipo,
            url_media: urlMedia,

            message_id: String(
                ctx.message_id ||
                ctx.messageId ||
                ctx.raw?.id ||
                ''
            ),

            timestamp: String(
                ctx.timestamp ||
                ctx.raw?.timestamp ||
                ''
            ),

            nombre_archivo:
                ctx.fileData?.filename ||
                ctx.raw?.document?.filename ||
                ctx.raw?.document?.file_name ||
                null,

            mime_type:
                ctx.fileData?.mime_type ||
                ctx.raw?.image?.mime_type ||
                ctx.raw?.document?.mime_type ||
                ctx.raw?.video?.mime_type ||
                null,

            media_id:
                ctx.fileData?.id ||
                ctx.raw?.image?.id ||
                ctx.raw?.document?.id ||
                ctx.raw?.video?.id ||
                null
        }

        if (!payload.telefono_remitente || !payload.message_id) {
            throw new Error(
                'El mensaje no contiene teléfono o identificador.'
            )
        }

        console.log('========== DATOS DEL MENSAJE RECIBIDO ==========')

        console.log('ctx.from:', ctx.from)
        console.log('ctx.body:', ctx.body)
        console.log('ctx.type:', ctx.type)

        console.log('Número remitente enviado a n8n:', payload.telefono_remitente)

        console.log('ID del mensaje:', payload.message_id)

        console.log('================================================')

        const esArchivo = tipo !== 'text'

        let response: Response

        // -----------------------------------------
        // MENSAJES DE TEXTO: MANTENER JSON ACTUAL
        // -----------------------------------------

        if (!esArchivo) {

            console.log('Enviando mensaje de texto a n8n:', {
                telefono: payload.telefono_remitente,
                message_id: payload.message_id
            })

            response = await fetch(WEBHOOK_N8N, {
                method: 'POST',

                headers: {
                    'Content-Type': 'application/json',
                    'X-BUILDERBOT-API-KEY': API_KEY_N8N
                },

                body: JSON.stringify(payload),

                signal: AbortSignal.timeout(60000)
            })

        } else {

            // -----------------------------------------
            // IMÁGENES, VIDEOS Y DOCUMENTOS
            // -----------------------------------------

            if (!urlMedia) {
                throw new Error(
                    'El mensaje contiene un archivo, pero no tiene una URL multimedia.'
                )
            }

            console.log('Descargando archivo desde MetaProvider:', {
                tipo,
                message_id: payload.message_id,
                mime_type: payload.mime_type
            })

            // MetaProvider necesita la URL en ctx.url o ctx.fileData.url.
            const contextoArchivo = {
                ...ctx,
                url: urlMedia
            }

            const buffer = await provider.saveBuffer(contextoArchivo)

            if (!buffer || buffer.length === 0) {
                throw new Error(
                    'MetaProvider no pudo descargar el archivo o devolvió un archivo vacío.'
                )
            }

            const mimeType = String(
                payload.mime_type ||
                (tipo === 'document' ? 'application/pdf' : 'application/octet-stream')
            )

            const extension = obtenerExtension(mimeType)

            const nombreArchivo = String(
                payload.nombre_archivo ||
                `geriapp-${payload.message_id}.${extension}`
            ).replace(/[\\/:*?"<>|]/g, '_')

            // Construir el formulario multipart.
            const formData = new FormData()

            // Enviar los metadatos como campos de texto.
            for (const [key, value] of Object.entries(payload)) {
                formData.append(
                    key,
                    value === null || value === undefined
                        ? ''
                        : String(value)
                )
            }

            // Convertir el Buffer a un Blob compatible con FormData.
            const archivoBlob = new Blob(
                [Uint8Array.from(buffer)],
                { type: mimeType }
            )

            // Debe coincidir con Field Name for Binary Data en n8n.
            formData.append(
                'archivo',
                archivoBlob,
                nombreArchivo
            )

            console.log('Enviando archivo binario a n8n:', {
                telefono: payload.telefono_remitente,
                message_id: payload.message_id,
                nombre_archivo: nombreArchivo,
                mime_type: mimeType,
                tamanio_bytes: buffer.length
            })

            response = await fetch(WEBHOOK_N8N, {
                method: 'POST',

                headers: {
                    'X-BUILDERBOT-API-KEY': API_KEY_N8N
                },

                // No establecer Content-Type manualmente.
                // fetch agrega automáticamente el boundary multipart.
                body: formData,

                signal: AbortSignal.timeout(120000)
            })
        }

        // -----------------------------------------
        // PROCESAR RESPUESTA DE N8N
        // -----------------------------------------

        const responseText = await response.text()

        if (!response.ok) {
            throw new Error(
                `n8n respondió HTTP ${response.status}: ${responseText}`
            )
        }

        let resultado: any

        try {
            resultado = JSON.parse(responseText)
        } catch {
            resultado = { respuesta: responseText }
        }

        const mensajeRespuesta =
            resultado.respuesta ||
            resultado.mensaje ||
            resultado.output ||
            resultado.text ||
            ''

        if (mensajeRespuesta) {
            await flowDynamic(String(mensajeRespuesta))
        } else {
            console.error(
                'n8n no devolvió una propiedad de respuesta reconocida:',
                resultado
            )

            await flowDynamic(
                'Tu solicitud fue recibida, pero no pudimos obtener una respuesta. Inténtalo nuevamente.'
            )
        }

    } catch (error) {
        console.error('Error comunicándose con n8n:', error)

        await flowDynamic(
            'En este momento tenemos dificultades para procesar tu mensaje. Por favor, inténtalo nuevamente en unos minutos.'
        )
    }
}

/**
 * Flujo para mensajes de texto.
 */
const welcomeFlow = addKeyword<Provider, Database>(EVENTS.WELCOME)
    .addAction(enviarMensajeAN8N)

/**
 * Flujo para imágenes y videos.
 */
const mediaFlow = addKeyword<Provider, Database>(EVENTS.MEDIA)
    .addAction(enviarMensajeAN8N)

/**
 * Flujo para documentos, como PDF.
 */
const documentFlow = addKeyword<Provider, Database>(EVENTS.DOCUMENT)
    .addAction(enviarMensajeAN8N)

/**
 * Inicialización principal de BuilderBot.
 */
const main = async () => {

    if (!WEBHOOK_N8N || !API_KEY_N8N) {
        throw new Error(
            'Configura BUILDERBOT_N8N_WEBHOOK_URL y BUILDERBOT_N8N_API_KEY en el .env.'
        )
    }

    const adapterFlow = createFlow([
        welcomeFlow,
        mediaFlow,
        documentFlow
    ])

    console.log('Variables de WhatsApp:', {
        token: Boolean(process.env.jwtToken),
        numberId: Boolean(process.env.numberId),
        verifyToken: Boolean(process.env.verifyToken),
        webhookN8N: Boolean(WEBHOOK_N8N),
        apiKeyN8N: Boolean(API_KEY_N8N)
    })

    const adapterProvider = createProvider(Provider, {
        jwtToken: process.env.jwtToken,
        numberId: process.env.numberId,
        verifyToken: process.env.verifyToken,
        version: 'v25.0'
    })

    console.log('Configuración del proveedor Meta:', {
        jwtToken: Boolean(process.env.jwtToken),
        numberId: Boolean(process.env.numberId),
        verifyToken: Boolean(process.env.verifyToken)
    })

    const adapterDB = new Database()

    const { handleCtx, httpServer } = await createBot({
        flow: adapterFlow,
        provider: adapterProvider,
        database: adapterDB
    })

    // -----------------------------------------
    // ENVIAR MENSAJES DESDE OTROS SERVICIOS
    // -----------------------------------------

    adapterProvider.server.post(
        '/v1/messages',
        handleCtx(async (bot, req, res) => {

            if (!bot) {
                res.writeHead(503, {
                    'Content-Type': 'application/json'
                })

                return res.end(JSON.stringify({
                    status: 'error',
                    message: 'Bot no disponible'
                }))
            }

            const { number, message, urlMedia } = req.body

            await bot.sendMessage(
                number,
                message,
                { media: urlMedia ?? null }
            )

            return res.end('sended')
        })
    )

    // -----------------------------------------
    // ACTIVAR FLUJO DE REGISTRO
    // -----------------------------------------

    adapterProvider.server.post(
        '/v1/register',
        handleCtx(async (bot, req, res) => {

            if (!bot) {
                res.writeHead(503, {
                    'Content-Type': 'application/json'
                })

                return res.end(JSON.stringify({
                    status: 'error',
                    message: 'Bot no disponible'
                }))
            }

            const { number, name } = req.body

            await bot.dispatch('REGISTER_FLOW', {
                from: number,
                name
            })

            return res.end('trigger')
        })
    )

    // -----------------------------------------
    // ACTIVAR FLUJO DE MUESTRAS
    // -----------------------------------------

    adapterProvider.server.post(
        '/v1/samples',
        handleCtx(async (bot, req, res) => {

            if (!bot) {
                res.writeHead(503, {
                    'Content-Type': 'application/json'
                })

                return res.end(JSON.stringify({
                    status: 'error',
                    message: 'Bot no disponible'
                }))
            }

            const { number, name } = req.body

            await bot.dispatch('SAMPLES', {
                from: number,
                name
            })

            return res.end('trigger')
        })
    )

    // -----------------------------------------
    // ADMINISTRAR LISTA NEGRA
    // -----------------------------------------

    adapterProvider.server.post(
        '/v1/blacklist',
        handleCtx(async (bot, req, res) => {

            if (!bot) {
                res.writeHead(503, {
                    'Content-Type': 'application/json'
                })

                return res.end(JSON.stringify({
                    status: 'error',
                    message: 'Bot no disponible'
                }))
            }

            const { number, intent } = req.body

            if (intent === 'remove') {
                bot.blacklist.remove(number)
            }

            if (intent === 'add') {
                bot.blacklist.add(number)
            }

            res.writeHead(200, {
                'Content-Type': 'application/json'
            })

            return res.end(JSON.stringify({
                status: 'ok',
                number,
                intent
            }))
        })
    )

    // -----------------------------------------
    // CONSULTAR LISTA NEGRA
    // -----------------------------------------

    adapterProvider.server.get(
        '/v1/blacklist/list',
        handleCtx(async (bot, req, res) => {

            if (!bot) {
                res.writeHead(503, {
                    'Content-Type': 'application/json'
                })

                return res.end(JSON.stringify({
                    status: 'error',
                    message: 'Bot no disponible'
                }))
            }

            const blacklist = bot.blacklist.getList()

            res.writeHead(200, {
                'Content-Type': 'application/json'
            })

            return res.end(JSON.stringify({
                status: 'ok',
                blacklist
            }))
        })
    )

    // -----------------------------------------
    // INICIAR SERVIDOR HTTP
    // -----------------------------------------

    console.log(`Iniciando servidor BuilderBot en puerto ${PORT}...`)

    httpServer(PORT)

    console.log(`Servidor BuilderBot iniciado en puerto ${PORT}`)
}

main().catch(error => {
    console.error('Error iniciando BuilderBot:', error)
    process.exit(1)
})
