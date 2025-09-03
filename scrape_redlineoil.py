import csv
import itertools
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://www.redlineoil.com"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def get_soup(url):
    """Fetch URL and return BeautifulSoup object."""
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.raise_for_status()
    return BeautifulSoup(res.text, "lxml")


def get_root_categories():
    soup = get_soup(BASE_URL)
    links = [a['href'] for a in soup.select('a[href^="/"]')]
    excluded = {
        '/', '/search', '/find-products-for-my-vehicle', '/news', '/technical-articles',
        '/racing-team', '/where-to-buy', '/product-lines', '/technical-info', '/contactus',
        '/register', '/login', '/why-red-line', '/professional-racing-teams', '/project-cars'
    }
    cats = [urljoin(BASE_URL, l) for l in links if l.count('/') == 1 and l not in excluded]
    return list(dict.fromkeys(cats))  # preserve order, remove duplicates


def gather_category_products(cat_url, product_links, visited_cats):
    if cat_url in visited_cats:
        return
    visited_cats.add(cat_url)
    soup = get_soup(cat_url)
    # recurse into subcategories
    for a in soup.select('.sub-category-item a, .sublist li a'):
        sub = urljoin(BASE_URL, a['href'])
        gather_category_products(sub, product_links, visited_cats)
    # collect product links with pagination
    while True:
        for a in soup.select('.product-item .picture a'):
            product_links.add(urljoin(BASE_URL, a['href']))
        next_link = soup.select_one('.pager li.next-page a')
        if next_link:
            soup = get_soup(urljoin(BASE_URL, next_link['href']))
        else:
            break


def fetch_price(product_id, payload):
    url = f"{BASE_URL}/addproducttocart/details/{product_id}/1"
    payload = {**payload, f'addtocart_{product_id}.EnteredQuantity': '1'}
    res = requests.post(url, headers=HEADERS, data=payload, timeout=15)
    res.raise_for_status()
    html = res.json()['updateflyoutcartsectionhtml']
    soup = BeautifulSoup(html, 'lxml')
    price_text = soup.select_one('.price').get_text(strip=True)
    return price_text.split(':')[-1]


def scrape_product(url):
    soup = get_soup(url)
    name = soup.select_one('h1').get_text(strip=True)
    short_desc = soup.select_one('.category-description')
    short_desc = short_desc.get_text(' ', strip=True) if short_desc else ''
    long_desc = soup.select_one('.product-details-description, .full-description')
    long_desc = long_desc.get_text(' ', strip=True) if long_desc else ''
    breadcrumbs = [b.get_text(strip=True) for b in soup.select('.breadcrumb a')]
    category = breadcrumbs[-2] if len(breadcrumbs) >= 2 else ''
    img = soup.select_one('.product-essential img, .gallery img')
    image_url = urljoin(BASE_URL, img['src']) if img else ''
    manufacturer = 'Red Line'
    product_id = soup.select_one('#product-details-form [data-productid]')
    product_id = product_id['data-productid'] if product_id else ''
    selects = soup.select('.attributes select')
    options = []
    for sel in selects:
        sel_name = sel['name']
        opts = []
        for opt in sel.select('option'):
            val = opt.get('value')
            text = opt.get_text(strip=True)
            if not val or text.lower().startswith('choose'):
                continue
            opts.append({'name': sel_name, 'value': val, 'text': text})
        if opts:
            options.append(opts)
    rows = []
    if options and product_id:
        # parent product row without price
        rows.append([name, '', short_desc, long_desc, category, image_url, manufacturer])
        for combo in itertools.product(*options):
            payload = {opt['name']: opt['value'] for opt in combo}
            try:
                price = fetch_price(product_id, payload)
            except Exception:
                price = ''
            variant_name = f"{name} - {' / '.join(opt['text'] for opt in combo)}"
            rows.append([variant_name, price, short_desc, long_desc, category, image_url, manufacturer])
    else:
        price_elem = soup.select_one('.product-price, span[itemprop="price"]')
        price = price_elem.get_text(strip=True) if price_elem else ''
        rows.append([name, price, short_desc, long_desc, category, image_url, manufacturer])
    return rows


def main(output_csv='redlineoil_products.csv', limit=None):
    product_links = set()
    visited_cats = set()
    for cat in get_root_categories():
        gather_category_products(cat, product_links, visited_cats)
    rows = []
    for i, link in enumerate(sorted(product_links)):
        if limit is not None and i >= limit:
            break
        try:
            rows.extend(scrape_product(link))
        except Exception as e:
            print(f"Error scraping {link}: {e}")
    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['name', 'price', 'short_description', 'long_description', 'category', 'image_url', 'manufacturer'])
        writer.writerows(rows)
    print(f"Saved {len(rows)} rows to {output_csv}")


if __name__ == '__main__':
    main()
