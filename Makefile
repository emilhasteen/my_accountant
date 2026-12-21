# Samma grind lokalt, i Stop-hooken och i CI.
.PHONY: gate status
gate:
	@python3 tools/bygg.py grind

status:
	@python3 tools/bygg.py status
