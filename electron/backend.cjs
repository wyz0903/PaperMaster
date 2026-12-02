const { spawn } = require('node:child_process');
const readline = require('node:readline');

class Backend {
  constructor(command, arguments_, options = {}) {
    this.pending = new Map();
    this.sequence = 0;
    this.closed = false;
    this.errors = '';
    this.process = spawn(command, arguments_, { ...options, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
    this.process.stderr.setEncoding('utf8');
    this.process.stderr.on('data', text => { this.errors = (this.errors + text).slice(-2000); });
    readline.createInterface({ input: this.process.stdout }).on('line', line => {
      try {
        const response = JSON.parse(line);
        const pending = this.pending.get(response.id);
        if (!pending) return;
        this.pending.delete(response.id);
        if (response.error) pending.reject(new Error(response.error));
        else pending.resolve(response.result);
      } catch (error) { this.fail(new Error(`Invalid database response: ${error.message}`)); }
    });
    this.process.on('error', error => this.fail(error));
    this.process.on('close', code => this.fail(new Error(`Database process exited (${code}). ${this.errors}`)));
    this.process.stdin.on('error', error => this.fail(error));
  }

  fail(error) {
    this.closed = true;
    for (const pending of this.pending.values()) pending.reject(error);
    this.pending.clear();
  }

  request(operation, arguments_ = {}) {
    if (this.closed) return Promise.reject(new Error('The database connection is closed. Restart PaperMaster.'));
    const id = ++this.sequence;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.process.stdin.write(JSON.stringify({ id, operation, arguments: arguments_ }) + '\n');
    });
  }

  close() { this.process.stdin.end(); }
}

module.exports = { Backend };
