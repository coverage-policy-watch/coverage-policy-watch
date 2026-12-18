.PHONY: test update render serve health

test:
	python3 -m unittest discover -s tests

update:
	python3 -m policywatch.cli update

render:
	python3 -m policywatch.cli render

serve:
	python3 -m http.server 8765 --directory site

health:
	python3 -m policywatch.cli health --days 3
