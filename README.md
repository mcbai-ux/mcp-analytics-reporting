# Analytics & Reporting MCP Server

MCP server integrating Google Analytics, Mixpanel, and custom dashboards.

## Features

- Google Analytics data retrieval
- Mixpanel event tracking
- Custom report generation
- Cross-platform analytics

## Setup

### Prerequisites
- Python 3.10+
- [FastMCP](https://github.com/jlowin/fastmcp)

### Installation

```bash
pip install -r requirements.txt
```

### Configuration

Copy the environment variables template and fill in your API credentials:

```bash
cp .env.example .env
# Edit .env with your API keys
```

### Running the Server

```bash
python server.py
```

## Environment Variables

See `server.py` for the required environment variables for each integration.

## License

MIT License - Microbiocol AI

## Author

Built by [Microbiocol AI](https://microbiocol.com)
