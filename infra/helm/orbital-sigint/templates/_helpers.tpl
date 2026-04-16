{{/*
Chart name.
*/}}
{{- define "orbital.name" -}}
{{ .Chart.Name }}
{{- end -}}

{{/*
Fully qualified release name.
*/}}
{{- define "orbital.fullname" -}}
{{ .Release.Name }}-{{ .Chart.Name }}
{{- end -}}

{{/*
Common labels applied to all resources.
*/}}
{{- define "orbital.labels" -}}
app.kubernetes.io/name: {{ include "orbital.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Database URL constructed from postgres values (asyncpg driver).
*/}}
{{- define "orbital.databaseUrl" -}}
postgresql+asyncpg://{{ .Values.postgres.credentials.username }}:{{ .Values.secrets.postgresPassword }}@postgres:5432/{{ .Values.postgres.credentials.database }}
{{- end -}}

{{/*
Sync database URL for Alembic migrations (psycopg2 driver).
*/}}
{{- define "orbital.databaseUrlSync" -}}
postgresql://{{ .Values.postgres.credentials.username }}:{{ .Values.secrets.postgresPassword }}@postgres:5432/{{ .Values.postgres.credentials.database }}
{{- end -}}

{{/*
Redis URL.
*/}}
{{- define "orbital.redisUrl" -}}
redis://redis:6379/0
{{- end -}}
