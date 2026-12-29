FROM node:24-slim
RUN npm i -g @agentclientprotocol/claude-agent-acp@0.118.1 @anthropic-ai/claude-code@2.1.353 \
 && userdel -r node && useradd -m bot
# The bot's rules, from the repo; managed settings can't be overridden, and the image is read-only
COPY claude-settings.json /etc/claude-code/managed-settings.json
# Who the bot is and what it can do; managed, so it can't edit it
COPY CLAUDE.md /etc/claude-code/CLAUDE.md
COPY catalog.js /usr/local/bin/catalog
COPY mailfile.js /usr/local/bin/mailfile
RUN chmod 755 /usr/local/bin/catalog /usr/local/bin/mailfile
USER bot
COPY start.js session.js bridge.js app.js publish.js claude.js /app/
CMD ["node", "/app/start.js"]
