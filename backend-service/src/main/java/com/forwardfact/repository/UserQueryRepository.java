package com.forwardfact.repository;

import com.forwardfact.model.UserQuery;
import org.springframework.data.mongodb.repository.MongoRepository;
import org.springframework.stereotype.Repository;

import java.util.List;

/**
 * Spring Data MongoDB repository for the UserQuery document.
 * Provides CRUD operations plus custom queries for history and stats.
 */
@Repository
public interface UserQueryRepository extends MongoRepository<UserQuery, String> {

    // History: most recent first (Pageable handles pagination)
    // Spring Data uses method name conventions for sorting
    List<UserQuery> findAllByOrderByCreatedAtDesc();

    // Count by verdict for stats
    long countByVerdict(String verdict);

    // Count by language for stats
    long countByLanguage(String language);
}
