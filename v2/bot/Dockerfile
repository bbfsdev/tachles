FROM node:24-slim
RUN npm i -g @agentclientprotocol/claude-agent-acp@0.118.1 @anthropic-ai/claude-code@2.1.353 \
 && userdel -r node && useradd -m bot
# The bot's rules, from the repo; managed settings can't be overridden, and the image is read-only
COPY claude-settings.json /etc/claude-code/managed-settings.json
USER bot
COPY bridge.js /app/
CMD ["node", "/app/bridge.js"]
