module.exports = {
  apps: [{
    name: "defendant-scraper",
    cwd: "/root/api",
    script: "scripts/06a_new_defendant_request.py",
    interpreter: "/root/api/.venv/bin/python",
    autorestart: true,
    watch: false,
    max_memory_restart: "1G",
    env: {
      NODE_ENV: "production",
      PYTHONUNBUFFERED: "1"
    }
  }]
}
