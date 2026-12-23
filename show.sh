for f in "$@"; do echo "== $f"; python3 -m menu_scraper $f --out out/$(basename $f); python3 -c "
import json,sys
for i in json.load(open('out/$(basename $f)/menu.json'))['items']: print('   ',i['section'],'|',i['name'],'|',i['description'],'|',[(p['size'],p['amount']) for p in i['prices']],i['currency'],i['currency_symbol'],i['availability'],i['flags'])"; done
