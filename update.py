"""Weekly TCGplayer prices of every Pokémon product, in one small file per set.

Reads the daily archives of https://tcgcsv.com (one a week, never the same one
twice, as its author asks) and adds a point for each to the files in OUT:

  index.json   {"v": 1, "updated": "2026-12-17", "groups": {"3170": [<ids>]}}
               ids of the products in each TCGplayer group (set), sorted; each
               one is written as the difference with the one before
  g/3170.json  {"v": 1, "days": ["2024-02-08", ...],
                "prices": {"42382": {"holofoil": [<start>, 1234, null, ...]}}}
               market price in US cents on days[start], days[start + 1]...
               null: TCGplayer gave no market price that day

Usage: python update.py OUT [--keep DIR]
--keep saves in DIR each archive and its Pokémon part: to check the result,
and not to ask for them again. Needs curl and 7z.
"""
import argparse, concurrent.futures as cf, datetime as dt, json, os, re, shutil, subprocess, sys, tempfile, threading, time

ARCHIVE = 'https://tcgcsv.com/archive/tcgplayer/prices-%s.ppmd.7z'
UPDATED = 'https://tcgcsv.com/last-updated.txt'
AGENT = 'HoloscanPriceArchive/1.0'
FIRST = dt.date(2024, 2, 8)
POKEMON = '3'


class Stop(Exception):
    pass


turn = threading.Lock()


def get(url):
    """Bytes of url, or None if it does not exist. One at a time and spaced:
    tcgcsv.com shuts out for 10 minutes whoever goes faster."""
    with turn:
        for wait in (3, 20, 60):
            r = subprocess.run(['curl', '-sSL', '--max-time', '120', '-A', AGENT, '-w', '%{stderr}%{http_code}', url],
                               capture_output=True)
            time.sleep(wait)
            status = r.stderr.decode(errors='replace').strip()
            code = status[-3:]
            if r.returncode == 0 and code == '200':
                return r.stdout
            if r.returncode == 0 and code == '404':
                return None
            if code[0] == '4':
                break
        raise Stop(f'cannot download {url}: {status}')


def unpack(path, day, to):
    # Not bsdtar: it fails on some of these archives (PPMd).
    exe = shutil.which('7z') or shutil.which('7za')
    subprocess.run([exe, 'x', '-y', f'-o{to}', path, f'{day}/{POKEMON}/*'], check=True, stdout=subprocess.DEVNULL)


def read_day(folder):
    """{product: (group, {print: cents})} of an unpacked archive."""
    out = {}
    for group in sorted(os.listdir(folder), key=int):
        with open(os.path.join(folder, group, 'prices'), encoding='utf-8') as f:
            rows = json.load(f)['results']
        for r in rows:
            price = r['marketPrice']
            if not price or price <= 0:
                continue
            kind = re.sub(r'\s+', '-', (r['subTypeName'] or 'Normal').strip().lower())
            out.setdefault(r['productId'], (int(group), {}))[1].setdefault(kind, round(price * 100))
    return out


def load(out):
    """days, {product: [group, {print: prices since the first day}]}."""
    path = os.path.join(out, 'index.json')
    if not os.path.exists(path):
        return [], {}
    days, products = [], {}
    with open(path, encoding='utf-8') as f:
        groups = json.load(f)['groups']
    for group in groups:
        with open(os.path.join(out, 'g', f'{group}.json'), encoding='utf-8') as f:
            data = json.load(f)
        days = data['days']
        for product, prints in data['prices'].items():
            products[int(product)] = [int(group), {k: [None] * v[0] + v[1:] for k, v in prints.items()}]
    return days, products


def add(days, products, day, prices):
    at = len(days)
    days.append(day)
    for product, (group, prints) in prices.items():
        known = products.setdefault(product, [group, {}])
        known[0] = group  # TCGplayer moves products now and then.
        for kind, cents in prints.items():
            values = known[1].setdefault(kind, [])
            values += [None] * (at - len(values)) + [cents]


def save(out, days, products):
    def write(name, text):
        path = os.path.join(out, name)
        with open(path + '.new', 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(path + '.new', path)

    def compact(o):
        return json.dumps(o, separators=(',', ':'))

    os.makedirs(os.path.join(out, 'g'), exist_ok=True)
    groups = {}
    for product in sorted(products):
        groups.setdefault(products[product][0], []).append(product)
    for group, ids in groups.items():
        lines = []
        for i in ids:
            prints = {}
            for kind, values in sorted(products[i][1].items()):
                start = next(n for n, v in enumerate(values) if v is not None)
                prints[kind] = [start] + values[start:]
            lines.append(f'"{i}":{compact(prints)}')
        # A line per product: small changes for git from one week to the next.
        write(f'g/{group}.json', f'{{"v":1,"days":{compact(days)},"prices":{{\n' + ',\n'.join(lines) + '\n}}\n')
    for name in os.listdir(os.path.join(out, 'g')):
        if name.endswith('.json') and int(name[:-5]) not in groups:
            os.remove(os.path.join(out, 'g', name))
    index = [f'"{g}":{compact([b - a for a, b in zip([0] + ids, ids)])}' for g, ids in sorted(groups.items())]
    write('index.json', f'{{"v":1,"updated":"{days[-1]}","groups":{{\n' + ',\n'.join(index) + '\n}}\n')


def week_from(first, last, keep):
    """(day, prices) of that day's archive or, if there is none, of the next
    one in the week. None if there is none yet."""
    for day in (first + dt.timedelta(n) for n in range(7)):
        if day > last:
            break
        kept = keep and os.path.join(keep, str(day))
        if kept and os.path.exists(kept):
            return str(day), read_day(kept)
        with tempfile.TemporaryDirectory() as tmp:
            saved = keep and os.path.join(keep, f'{day}.7z')
            if saved and os.path.exists(saved):
                with open(saved, 'rb') as f:
                    data = f.read()
            else:
                data = get(ARCHIVE % day)
            if data is None:
                print(day, 'no archive')
                continue
            path = os.path.join(tmp, 'a.7z')
            with open(path, 'wb') as f:
                f.write(data)
            if saved:
                os.makedirs(keep, exist_ok=True)
                shutil.copyfile(path, saved)
            unpack(path, day, tmp)
            folder = os.path.join(tmp, str(day), POKEMON)
            prices = read_day(folder)
            if kept:
                shutil.copytree(folder, kept + '.new', dirs_exist_ok=True)
                os.replace(kept + '.new', kept)
            return str(day), prices
    return None


def main():
    args = argparse.ArgumentParser()
    args.add_argument('out')
    args.add_argument('--keep')
    args = args.parse_args()
    last = dt.date.fromisoformat(get(UPDATED).decode()[:10])
    days, products = load(args.out)
    week = FIRST
    while days and week <= dt.date.fromisoformat(days[-1]):
        week += dt.timedelta(7)
    weeks = [week + dt.timedelta(7 * n) for n in range((last - week).days // 7 + 1)] if week <= last else []
    before = sum(1 for _, prints in products.values() if any(len(v) == len(days) for v in prints.values()))
    added = 0
    problem = None
    # Unpacking is the slow part: a few at a time, added in order.
    with cf.ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        try:
            for found in pool.map(lambda w: week_from(w, last, args.keep), weeks):
                if found is None:
                    continue
                day, prices = found
                if len(prices) < before * 0.8:
                    raise Stop(f'{day}: only {len(prices)} products with a price, {before} the week before')
                add(days, products, day, prices)
                before = len(prices)
                added += 1
                print(day, len(prices), 'products', flush=True)
        except Stop as e:
            problem = str(e)  # What came before it is good, and saved.
            pool.shutdown(cancel_futures=True)
    if added:
        save(args.out, days, products)
    print(added, 'weeks added')
    if problem:
        sys.exit(problem)


if __name__ == '__main__':
    main()
