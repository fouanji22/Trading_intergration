#!/bin/bash
# Run these commands yourself in a terminal, from the folder
# containing the project files (README.md, auth_setup.py, schwab_client.py,
# webhook_server.py, requirements.txt, .env.example, .gitignore).

git init
git add .
git commit -m "Initial commit: Schwab-TradingView webhook bridge"
git branch -M main
git remote add origin https://github.com/fouanji22/Trading_intergration.git
git push -u origin main
# When prompted for a password, paste a NEW personal access token
# (create one at github.com -> Settings -> Developer settings -> Tokens)
