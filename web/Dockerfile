FROM node:22-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG BLOOM_API_URL=http://api:8000
ENV BLOOM_API_URL=$BLOOM_API_URL
RUN npm run build
CMD ["npm", "start"]
