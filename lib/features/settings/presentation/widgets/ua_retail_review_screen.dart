import 'package:flutter/material.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_data_source.dart';

/// Name-only matches are deliberately separate from the food diary.
class UARetailReviewScreen extends StatefulWidget {
  const UARetailReviewScreen({required this.catalog, super.key});

  final UAFoodDbDataSource catalog;

  @override
  State<UARetailReviewScreen> createState() => _UARetailReviewScreenState();
}

class _UARetailReviewScreenState extends State<UARetailReviewScreen> {
  int _start = 0;
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final rows = widget.catalog.reviewPage(_query, _start);
    return Scaffold(
      appBar: AppBar(title: const Text('Назви для перевірки')),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Перевірте харчову цінність на етикетці. Ці позиції не можна додати до щоденника з довідника.',
                      ),
                      const SizedBox(height: 12),
                      Semantics(
                        identifier: 'retail-review-search',
                        child: TextField(
                          decoration: const InputDecoration(
                            prefixIcon: Icon(Icons.search),
                            labelText: 'Назва, бренд або мережа',
                            border: OutlineInputBorder(),
                          ),
                          onChanged: (value) => setState(() {
                            _query = value;
                            _start = 0;
                          }),
                        ),
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: rows.isEmpty
                      ? const Center(child: Text('Збігів немає'))
                      : ListView.builder(
                          key: ValueKey((_query, _start)),
                          itemCount: rows.length,
                          itemBuilder: (_, i) => ListTile(
                            title: SelectableText(rows[i].title),
                            subtitle: Text(rows[i].source),
                          ),
                        ),
                ),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                  children: [
                    Semantics(
                      identifier: 'retail-review-previous',
                      child: IconButton(
                        tooltip: 'Попередня сторінка',
                        icon: const Icon(Icons.chevron_left),
                        onPressed: _start == 0
                            ? null
                            : () => setState(() => _start -= 50),
                      ),
                    ),
                    if (rows.isNotEmpty)
                      Text('${_start + 1}–${_start + rows.length}'),
                    Semantics(
                      identifier: 'retail-review-next',
                      child: IconButton(
                        tooltip: 'Наступна сторінка',
                        icon: const Icon(Icons.chevron_right),
                        onPressed:
                            rows.length < 50 ||
                                widget.catalog
                                    .reviewPage(_query, _start + 50)
                                    .isEmpty
                            ? null
                            : () => setState(() => _start += 50),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
