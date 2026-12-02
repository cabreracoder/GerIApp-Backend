# Etapa 1: Construcción de BuilderBot
FROM node:22-alpine AS builder

WORKDIR /app

# Dependencias necesarias para compilar módulos nativos
RUN apk add --no-cache python3 make g++ git

# Copiar archivos de dependencias
COPY package.json package-lock.json ./

# Instalar dependencias con npm
RUN npm ci

# Copiar el código fuente
COPY . .

# Compilar TypeScript y generar dist
RUN npm run build


# Etapa 2: Imagen de producción
FROM node:22-alpine AS deploy

WORKDIR /app

ENV NODE_ENV=production

# Copiar archivos necesarios
COPY package.json package-lock.json ./

# Instalar únicamente dependencias de producción
RUN npm ci --omit=dev

# Copiar archivos generados
COPY --from=builder /app/dist ./dist
COPY --from=builder /app/assets ./assets

# Puerto proporcionado por Railway
ENV PORT=3008

EXPOSE 3008

# Iniciar BuilderBot
CMD ["npm", "start"]