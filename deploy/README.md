# Ansible setup

Develop on the Mac, then push the same working copy to the server (no GitHub push needed).

Dev (needs Docker; re-run after code changes):

```bash
ansible-playbook -i deploy/inventory.ini deploy/playbook.yml -l localhost
docker compose logs -f   # first start downloads data, 10-20 min
```

Deploy to the Mac mini (Docker Desktop must be running there):

```bash
ansible-playbook -i deploy/inventory.ini deploy/playbook.yml -l server
```

This also starts the Cloudflare tunnel, using `TUNNEL_TOKEN` from the git-ignored `.env`. In the Cloudflare
dashboard, the tunnel's public hostname must point to `http://market-lab:8810`.

The app has no login: put a Cloudflare Access policy on that hostname, or anyone who knows it can use the dashboard.

Refresh data and backtest: `docker compose exec market-lab python -m lab.setup` in the app folder.

Static IP (optional): put the instance under `[proxy]` in `inventory.ini`, then run
`ansible-playbook -i deploy/inventory.ini deploy/proxy.yml` and deploy again. Containers on the mini can then use
`http://proxy-tunnel:8888`, which reaches Upstox, Angel One and ifconfig.me only.
