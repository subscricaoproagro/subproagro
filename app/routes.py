from __future__ import annotations
from flask import Blueprint, jsonify, request, render_template_string
import threading
import io
import sys
import time

bp = Blueprint("routes", __name__)

# Simple in-memory job registry
_jobs: dict[str, dict] = {}

HTML_PAGE = """
<!doctype html>
<html lang=pt-br>
	<head>
		<meta charset=utf-8>
		<meta name=viewport content="width=device-width, initial-scale=1">
		<title>Plataforma PSR</title>
		<style>
			body { font-family: system-ui, Arial, sans-serif; margin: 20px; }
			label { display:block; margin: 8px 0 4px; }
			input, select, button, textarea { font-size: 14px; padding: 8px; }
			.row { display:flex; gap:20px; flex-wrap:wrap; }
			.card { border:1px solid #ddd; border-radius:8px; padding:16px; }
			#logs { width:100%; height:280px; white-space:pre-wrap; background:#0b1021; color:#e3e7ff; border-radius:6px; }
			button { background:#2563eb; color:#fff; border:none; border-radius:6px; cursor:pointer; }
			button:disabled { opacity:.6; cursor:not-allowed; }
		</style>
	</head>
	<body>
		<h2>Plataforma PSR — Execução</h2>
		<div class=row>
			<div class=card style="flex:1 1 360px;">
				<form id=runForm onsubmit="return false;">
					<label>ID da proposta</label>
					<input id=id_proposta placeholder="123" required>
					<label>Nome do proponente</label>
					<input id=nome_proponente placeholder="Fulano da Silva" required>
					<label>CPF/CNPJ</label>
					<input id=cpf placeholder="000.000.000-00" required>
					<label>Cultura desejada</label>
					<input id=cultura placeholder="soja" required>
					<div style="margin-top:12px;">
						<button id=btnExecutar>Executar</button>
					</div>
				</form>
			</div>
			<div class=card style="flex:2 1 500px;">
				<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;">
					<h3 style="margin:0;">Logs</h3>
					<button id=btnLimpar type=button>Limpar</button>
				</div>
				<textarea id=logs readonly></textarea>
			</div>
		</div>

		<script>
			const logs = document.getElementById('logs');
			const btn = document.getElementById('btnExecutar');
			const btnLimpar = document.getElementById('btnLimpar');
			let currentJobId = null;
			let pollTimer = null;

			function append(text){ logs.value += text + "\n"; logs.scrollTop = logs.scrollHeight; }

			async function startJob(){
				btn.disabled = true;
				logs.value = '';
				const payload = {
					id_proposta: document.getElementById('id_proposta').value,
					nome_proponente: document.getElementById('nome_proponente').value,
					cpf: document.getElementById('cpf').value,
					cultura_desejada: document.getElementById('cultura').value,
				};
				const res = await fetch('/api/run', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
				const data = await res.json();
				currentJobId = data.job_id;
				append('Job iniciado: ' + currentJobId);
				poll();
			}

			async function poll(){
				if(!currentJobId) return;
				pollTimer && clearTimeout(pollTimer);
				const res = await fetch('/api/logs/' + currentJobId);
				const data = await res.json();
				logs.value = data.logs;
				logs.scrollTop = logs.scrollHeight;
				if(data.status === 'running'){
					pollTimer = setTimeout(poll, 1000);
				} else {
					append('Status: ' + data.status);
					btn.disabled = false;
				}
			}

			btn.addEventListener('click', startJob);
			btnLimpar.addEventListener('click', () => { logs.value=''; });
		</script>
	</body>
</html>
"""


def _run_with_capture(target, job_id: str, kwargs: dict) -> None:
	buffer = io.StringIO()
	original_stdout = sys.stdout
	original_stderr = sys.stderr
	_jobs[job_id]["status"] = "running"
	try:
		sys.stdout = buffer
		sys.stderr = buffer
		target(**kwargs)
		_jobs[job_id]["status"] = "finished"
	except Exception as exc:  # noqa: BLE001
		print(f"Erro: {exc}")
		_jobs[job_id]["status"] = "error"
	finally:
		_jobs[job_id]["logs"] = buffer.getvalue()
		sys.stdout = original_stdout
		sys.stderr = original_stderr


@bp.get("/")
def index():
	return render_template_string(HTML_PAGE)


@bp.post("/api/run")
def api_run():
	data = request.get_json(force=True)
	job_id = str(int(time.time() * 1000))
	_jobs[job_id] = {"status": "queued", "logs": ""}

	# Deferred import to keep startup light
	from .processor import executar_para_proponente

	kwargs = {
		"id_proposta": data.get("id_proposta", ""),
		"nome_proponente": data.get("nome_proponente", ""),
		"cpf": data.get("cpf", ""),
		"cultura_desejada": data.get("cultura_desejada", ""),
	}

	thread = threading.Thread(target=_run_with_capture, args=(executar_para_proponente, job_id, kwargs), daemon=True)
	thread.start()

	return jsonify({"job_id": job_id})


@bp.get("/api/logs/<job_id>")
def api_logs(job_id: str):
	job = _jobs.get(job_id)
	if not job:
		return jsonify({"error": "job_not_found"}), 404
	return jsonify({"status": job["status"], "logs": job.get("logs", "")})