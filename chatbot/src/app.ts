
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
 * Envía el mensaje recibido a n8n
 * y devuelve la respuesta al familiar.
 */
const enviarMensajeAN8N = async (ctx: any, { flowDynamic }: any) => {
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
            null

        const payload = {
            telefono_remitente: String(ctx.from || ''),

            mensaje: tipo === 'text'
                ? String(ctx.body || '')
                : String(
                    ctx.caption ||
                    ctx.raw?.image?.caption ||
                    ctx.raw?.document?.caption ||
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
                null,

            mime_type:
                ctx.fileData?.mime_type ||
                ctx.raw?.image?.mime_type ||
                ctx.raw?.document?.mime_type ||
                null,

            media_id:
                ctx.fileData?.id ||
                ctx.raw?.image?.id ||
                ctx.raw?.document?.id ||
                null
        }

        if (!payload.telefono_remitente || !payload.message_id) {
            throw new Error('El mensaje no contiene teléfono o identificador.')
        }

        console.log('Enviando mensaje a n8n:', {
            tipo: payload.tipo_mensaje,
            telefono: payload.telefono_remitente,
            message_id: payload.message_id,
            tiene_media: Boolean(payload.url_media)
        })

        const response = await fetch(WEBHOOK_N8N, {
            method: 'POST',

            headers: {
                'Content-Type': 'application/json',
                'X-BUILDERBOT-API-KEY': API_KEY_N8N
            },

            body: JSON.stringify(payload),

            signal: AbortSignal.timeout(60000)
        })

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

    // Validar variables de conexión con n8n.
    if (!WEBHOOK_N8N || !API_KEY_N8N) {
        throw new Error(
            'Configura BUILDERBOT_N8N_WEBHOOK_URL y BUILDERBOT_N8N_API_KEY en el .env.'
        )
    }

    // Crear flujos.
    const adapterFlow = createFlow([
        welcomeFlow,
        mediaFlow,
        documentFlow
    ])

    // Verificar variables de entorno.
    console.log('Variables de WhatsApp:', {
        token: Boolean(process.env.jwtToken),
        numberId: Boolean(process.env.numberId),
        verifyToken: Boolean(process.env.verifyToken),
        webhookN8N: Boolean(WEBHOOK_N8N),
        apiKeyN8N: Boolean(API_KEY_N8N)
    })

    // Crear proveedor de WhatsApp.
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

    // Crear base de datos en memoria.
    const adapterDB = new Database()

    // Inicializar bot.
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

// -----------------------------------------
// EJECUTAR APLICACIÓN
// -----------------------------------------

main().catch(error => {
    console.error('Error iniciando BuilderBot:', error)
    process.exit(1)
}) 